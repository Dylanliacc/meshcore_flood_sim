"""
MeshCore 节点行为模块
实现每个 Mesh 节点的完整行为逻辑
对应 MeshCore/src/Mesh.cpp 和 Dispatcher.cpp
"""
import simpy
from typing import Set, Dict, List, Optional, Callable
from dataclasses import dataclass, field
import random

from .config import MeshCoreConfig
from .packet import (
    MeshCorePacket, MeshMessage, RouteType, PayloadType,
    AdvertData, TraceData, create_advert_packet, create_trace_packet,
    PATH_HASH_SIZE
)
from .phy import (
    calculate_distance, calculate_rssi, calculate_snr, 
    can_receive, calculate_airtime, packet_score, calc_rx_delay
)
from .mac import (
    RandomNumberGenerator, get_retransmit_delay, get_cad_fail_retry_delay,
    get_direct_retransmit_delay, calculate_priority, ChannelState
)
from .broadcast import BroadcastPipe, PacketQueue
from .routing import (
    FloodOptimizer, FloodOptConfig, FloodStats, RoutingMetrics,
    create_flood_optimizer, FloodOptimization
)
from .identity import LocalIdentity, create_identity_from_node_id


@dataclass
class NodeStats:
    """节点统计数据"""
    packets_sent: int = 0
    packets_received: int = 0
    packets_forwarded: int = 0
    packets_dropped: int = 0
    packets_collided: int = 0
    packets_queue_overflow: int = 0      # 队列溢出丢弃
    packets_weak_signal: int = 0         # 信号太弱丢弃
    packets_duplicate: int = 0           # 重复包丢弃
    messages_generated: int = 0
    messages_delivered: int = 0
    total_tx_time: float = 0.0
    total_rx_time: float = 0.0
    channel_busy_count: int = 0          # 信道忙次数


class MeshCoreNode:
    """
    MeshCore 节点模拟
    
    实现混合路由模式：节点既能主动发送消息，又能转发其他节点的消息。
    每个节点运行三个并行协程：
    - generate_message: 生成新消息
    - transmit: 发送数据包
    - receive: 接收和处理数据包
    """
    
    def __init__(self, 
                 env: simpy.Environment,
                 node_id: int,
                 x: float, 
                 y: float,
                 bc_pipe: BroadcastPipe,
                 config: MeshCoreConfig,
                 nodes_list: List['MeshCoreNode'] = None,
                 enable_message_gen: bool = True):
        """
        初始化节点
        
        Args:
            env: SimPy 环境
            node_id: 节点 ID
            x, y: 节点位置坐标
            bc_pipe: 广播管道
            config: 配置对象
            nodes_list: 所有节点列表（用于距离计算）
            enable_message_gen: 是否启用消息生成
        """
        self.env = env
        self.node_id = node_id
        self.x = x
        self.y = y
        self.bc_pipe = bc_pipe
        self.config = config
        self.nodes_list = nodes_list or []
        
        # 随机数生成器
        seed = config.SEED + node_id if config.SEED else None
        self.rng = RandomNumberGenerator(seed)
        
        # 节点身份 (对应 MeshCore 的 self_id)
        # 使用 Identity 系统生成基于公钥的哈希
        self.self_id = create_identity_from_node_id(node_id, config.SEED)
        
        # 状态
        self.hop_limit = config.HOP_LIMIT
        self.seq_counter = 0
        
        # 去重表 (对应 MeshTables::hasSeen)
        self.seen_packet_hashes: Set[bytes] = set()
        
        # 对等路径表 (对应直接路由) - key: 目标节点ID, value: 路径字节
        self.peer_paths: Dict[int, bytes] = {}
        self.peer_path_quality: Dict[int, float] = {}  # 路径质量 (SNR)
        
        # 路由模式 ('flood', 'direct', 'hybrid')
        self.routing_mode: str = 'flood'
        
        # 数据包队列
        self.packet_queue = PacketQueue(env)
        
        # 信道状态
        self.channel = ChannelState(config)
        
        # 接收管道
        self.rx_pipe = bc_pipe.get_output_conn(node_id)
        
        # 发射器资源（保证同一时间只发一个包）
        self.transmitter = simpy.Resource(env, capacity=1)
        
        # 统计
        self.stats = NodeStats()
        
        # 回调
        self.on_message_received: Optional[Callable] = None
        self.on_advert_received: Optional[Callable] = None  # (node, identity, timestamp, app_data)
        self.on_trace_completed: Optional[Callable] = None  # (node, tag, auth_code, snr_path, hash_path)
        
        # 下一次允许发送的时间
        self.next_tx_time: float = 0.0
        
        # 正在接收的数据包列表 (用于碰撞检测)
        self.receiving_packets: List[tuple] = []  # (packet, start_time, end_time)
        
        # ===== 泛洪优化器 =====
        flood_opt_config = FloodOptConfig(
            base_forward_prob=config.BASE_FORWARD_PROB,
            min_forward_prob=config.MIN_FORWARD_PROB,
            congestion_threshold=config.CONGESTION_THRESHOLD,
            congestion_decay=config.CONGESTION_DECAY,
            snr_threshold=config.SNR_THRESHOLD,
            snr_scale=config.SNR_SCALE,
            gossip_prob=config.GOSSIP_PROB,
        )
        self.flood_optimizer = create_flood_optimizer(
            strategy=config.FLOOD_OPTIMIZATION,
            config=flood_opt_config,
            seed=seed
        )
        self.flood_stats = FloodStats()
        
        # 启动进程
        if enable_message_gen:
            env.process(self.generate_message_process())
        env.process(self.receive_process())
        env.process(self.transmit_process())
    
    def has_seen(self, packet: MeshCorePacket) -> bool:
        """
        检查是否已见过该数据包 (去重)
        对应 MeshTables::hasSeen()
        
        Args:
            packet: 数据包
        
        Returns:
            是否已见过
        """
        pkt_hash = packet.calculate_hash()
        if pkt_hash in self.seen_packet_hashes:
            return True
        self.seen_packet_hashes.add(pkt_hash)
        return False
    
    def clear_seen(self, packet: MeshCorePacket):
        """从去重表中移除"""
        pkt_hash = packet.calculate_hash()
        self.seen_packet_hashes.discard(pkt_hash)
    
    def learn_path(self, source_node_id: int, path: bytes, snr: float):
        """
        从收到的数据包中学习路径
        对应 MeshCore 中的路径学习机制
        
        Args:
            source_node_id: 原始发送者节点ID
            path: 数据包经过的路径
            snr: 接收时的信噪比
        """
        if source_node_id == self.node_id:
            return
        
        # 反转路径作为到达源节点的路由
        reverse_path = path[::-1]
        
        # 检查是否是更好的路径 (更高的 SNR 或更短的路径)
        existing_quality = self.peer_path_quality.get(source_node_id, float('-inf'))
        existing_path = self.peer_paths.get(source_node_id, b'')
        
        # 如果 SNR 更高，或者路径更短且 SNR 相当，则更新
        if snr > existing_quality or (len(reverse_path) < len(existing_path) and snr > existing_quality - 3):
            self.peer_paths[source_node_id] = reverse_path
            self.peer_path_quality[source_node_id] = snr
            
            if self.config.VERBOSE:
                print(f"[{self.env.now:.1f}] Node {self.node_id}: Learned path to {source_node_id}, "
                      f"hops={len(reverse_path)}, SNR={snr:.1f}")
    
    def get_path_to(self, dest_node_id: int) -> Optional[bytes]:
        """
        获取到目标节点的路径
        
        Args:
            dest_node_id: 目标节点ID
        
        Returns:
            路径字节，如果没有则返回 None
        """
        return self.peer_paths.get(dest_node_id)
    
    def has_path_to(self, dest_node_id: int) -> bool:
        """检查是否有到达目标节点的路径"""
        return dest_node_id in self.peer_paths
    
    def set_routing_mode(self, mode: str):
        """
        设置路由模式
        
        Args:
            mode: 'flood', 'direct', 'hybrid'
        """
        if mode in ('flood', 'direct', 'hybrid'):
            self.routing_mode = mode
    
    def generate_message_process(self):
        """
        消息生成进程
        按指数分布间隔生成新消息
        """
        # 初始随机延迟，避免所有节点同时开始
        yield self.env.timeout(self.rng.random_float(0, self.config.MESSAGE_PERIOD))
        
        while True:
            # 等待下一个消息生成时间（指数分布）
            interval = random.expovariate(1.0 / self.config.MESSAGE_PERIOD)
            yield self.env.timeout(interval)
            
            # 生成消息
            self.seq_counter += 1
            msg = MeshMessage(
                orig_node_id=self.node_id,
                dest_id=-1,  # 广播
                gen_time=self.env.now,
                seq=self.seq_counter,
                payload=b'Hello from node %d' % self.node_id,
                msg_type=PayloadType.TXT_MSG
            )
            
            self.stats.messages_generated += 1
            
            if self.config.VERBOSE:
                print(f"[{self.env.now:.1f}] Node {self.node_id}: Generated message seq={msg.seq}")
            
            # 创建数据包并发送
            packet = self.create_text_message_packet(msg)
            
            # 根据路由模式选择发送方式
            if self.routing_mode == 'flood':
                self.send_flood(packet)
            elif self.routing_mode == 'direct':
                # 随机选择一个已知路径的目标
                if self.peer_paths:
                    dest_id = self.rng.rng.choice(list(self.peer_paths.keys()))
                    path = self.peer_paths[dest_id]
                    self.send_direct(packet, path)
                else:
                    # 没有已知路径，回退到洪泛
                    self.send_flood(packet)
            else:  # hybrid
                # 混合模式：有路径用直接，没路径用洪泛
                self.send_flood(packet)
    
    def create_text_message_packet(self, msg: MeshMessage) -> MeshCorePacket:
        """创建文本消息数据包"""
        packet = MeshCorePacket(
            payload=msg.payload,
            payload_len=len(msg.payload),
            orig_tx_node_id=msg.orig_node_id,
            tx_node_id=self.node_id,
            seq=msg.seq,
            hop_limit=self.hop_limit,
            tx_power=self.config.TX_POWER,
        )
        packet.payload_type = msg.msg_type
        packet.route_type = RouteType.FLOOD
        
        # 计算空中时间
        packet.time_on_air = calculate_airtime(packet.get_raw_length(), self.config)
        
        return packet
    
    def send_flood(self, packet: MeshCorePacket, delay_millis: float = 0):
        """
        以洪泛模式发送数据包
        对应 Mesh::sendFlood()
        
        Args:
            packet: 数据包
            delay_millis: 延迟时间 (ms)
        """
        packet.route_type = RouteType.FLOOD
        packet.path_len = 0
        packet.path = b''
        
        # 标记为已发送，避免被转发回来
        self.has_seen(packet)
        
        # 计算优先级
        priority = calculate_priority(packet.payload_type, packet.path_len, False)
        
        # 加入发送队列
        scheduled_time = self.env.now + delay_millis
        self.packet_queue.queue_outbound(packet, priority, scheduled_time)
    
    def send_direct(self, packet: MeshCorePacket, path: bytes, delay_millis: float = 0):
        """
        以直接路由模式发送数据包
        对应 Mesh::sendDirect()
        
        Args:
            packet: 数据包
            path: 路由路径
            delay_millis: 延迟时间 (ms)
        """
        packet.route_type = RouteType.DIRECT
        packet.path = path
        packet.path_len = len(path)
        
        # 标记为已发送
        self.has_seen(packet)
        
        # 计算优先级
        priority = calculate_priority(packet.payload_type, packet.path_len, True)
        
        # 加入发送队列
        scheduled_time = self.env.now + delay_millis
        self.packet_queue.queue_outbound(packet, priority, scheduled_time)
    
    def transmit_process(self):
        """
        发送进程
        从队列中取出数据包并发送
        """
        while True:
            # 等待一个时间片
            yield self.env.timeout(1)
            
            # 检查是否有数据包要发送
            if self.packet_queue.get_outbound_count() == 0:
                continue
            
            # 检查是否在静默期
            if self.env.now < self.next_tx_time:
                continue
            
            # LBT: 检查信道是否忙
            if self.channel.is_busy(self.env.now):
                # CAD 失败，等待重试
                retry_delay = get_cad_fail_retry_delay(self.rng)
                self.next_tx_time = self.env.now + retry_delay
                self.stats.channel_busy_count += 1
                continue
            
            # 请求发射器资源
            with self.transmitter.request() as req:
                yield req
                
                # 获取下一个数据包
                packet = self.packet_queue.get_next_outbound()
                if packet is None:
                    continue
                
                # 发送
                packet.start_time = self.env.now
                packet.tx_node_id = self.node_id
                
                if self.config.VERBOSE:
                    route = "Flood" if packet.is_flood else "Direct"
                    print(f"[{self.env.now:.1f}] Node {self.node_id}: TX {route} "
                          f"type={packet.payload_type.name} len={packet.get_raw_length()}")
                
                # 广播
                self.bc_pipe.broadcast(packet, self.node_id)
                
                # 等待发送完成
                yield self.env.timeout(packet.time_on_air)
                
                # 更新统计
                self.stats.packets_sent += 1
                self.stats.total_tx_time += packet.time_on_air
                
                # 设置空中时间预算延迟
                budget_delay = packet.time_on_air * self.config.AIRTIME_BUDGET_FACTOR
                self.next_tx_time = self.env.now + budget_delay
    
    def receive_process(self):
        """
        接收进程
        从接收管道获取数据包并处理，包含碰撞检测
        """
        while True:
            # 等待数据包
            packet = yield self.rx_pipe.get()
            
            # 忽略自己发送的包
            if packet.tx_node_id == self.node_id:
                continue
            
            # 计算 RSSI
            sender = self._find_node(packet.tx_node_id)
            if sender is None:
                continue
            
            distance = calculate_distance(self.x, self.y, sender.x, sender.y)
            rssi = calculate_rssi(packet.tx_power, distance, self.config)
            snr = calculate_snr(rssi, self.config)
            
            # 检查是否能接收
            if not can_receive(rssi, self.config):
                self.stats.packets_weak_signal += 1
                continue
            
            # 记录接收状态
            packet.rssi_at_node[self.node_id] = rssi
            packet.snr = snr
            
            # 碰撞检测：检查是否与正在接收的其他包时间重叠
            current_time = self.env.now
            packet_end_time = current_time + packet.time_on_air
            
            # 清理已完成接收的包
            self.receiving_packets = [
                (p, s, e) for p, s, e in self.receiving_packets if e > current_time
            ]
            
            # 检查碰撞
            collided = False
            for other_pkt, other_start, other_end in self.receiving_packets:
                # 时间重叠检测
                if not (packet_end_time <= other_start or current_time >= other_end):
                    # 功率碰撞检测（捕获效应）
                    other_rssi = other_pkt.rssi_at_node.get(self.node_id, -200)
                    power_diff = abs(rssi - other_rssi)
                    
                    if power_diff < self.config.CAPTURE_THRESHOLD:
                        # 双方都碰撞
                        collided = True
                        self.stats.packets_collided += 1
                        if self.config.VERBOSE:
                            print(f"[{self.env.now:.1f}] Node {self.node_id}: COLLISION! "
                                  f"packets from {packet.tx_node_id} and {other_pkt.tx_node_id}")
                        break
                    elif rssi < other_rssi:
                        # 弱信号被强信号覆盖
                        collided = True
                        self.stats.packets_collided += 1
                        break
            
            if collided:
                continue
            
            # 将当前包加入正在接收列表
            self.receiving_packets.append((packet, current_time, packet_end_time))
            
            # 更新接收时间统计
            self.stats.total_rx_time += packet.time_on_air
            
            # 计算质量分数和接收延迟
            score = packet_score(snr, packet.get_raw_length(), self.config)
            rx_delay = calc_rx_delay(score, packet.time_on_air, self.config)
            
            if packet.is_flood and rx_delay > self.config.RX_DELAY_THRESHOLD:
                # 延迟处理（用于评分较低的洪泛包）
                self.packet_queue.queue_inbound(packet, self.env.now + rx_delay)
                # 启动延迟处理检查
                self.env.process(self._check_inbound_queue())
            else:
                # 立即处理
                self._process_received_packet(packet)
    
    def _check_inbound_queue(self):
        """检查延迟接收队列"""
        yield self.env.timeout(1)  # 短暂延迟
        packet = self.packet_queue.get_next_inbound()
        if packet:
            self._process_received_packet(packet)
    
    def _process_received_packet(self, packet: MeshCorePacket):
        """
        处理接收到的数据包
        对应 Mesh::onRecvPacket()
        
        Args:
            packet: 接收到的数据包
        """
        # 检查是否已见过（去重）
        pkt_hash = packet.calculate_hash()
        if pkt_hash in self.seen_packet_hashes:
            # 隐式确认 (Implicit ACK):
            # 如果收到重复包，且该包正在我的发送队列中等待（延迟发送），
            # 说明邻居已经转发了，我可以取消发送以减少冗余。
            self._check_implicit_ack(pkt_hash, packet.snr)
            
            self.stats.packets_duplicate += 1
            return
        self.seen_packet_hashes.add(pkt_hash)
        
        self.stats.packets_received += 1
        
        # 追踪消息投递：如果这是来自其他节点的消息（不是自己发的），记录成功投递
        # 只计算应用层消息 (TXT_MSG)，不计算控制消息 (ADVERT, TRACE 等)
        if packet.orig_tx_node_id != self.node_id and packet.payload_type == PayloadType.TXT_MSG:
            self.stats.messages_delivered += 1
        
        if self.config.VERBOSE:
            route = "Flood" if packet.is_flood else "Direct"
            print(f"[{self.env.now:.1f}] Node {self.node_id}: RX {route} from {packet.tx_node_id} "
                  f"type={packet.payload_type.name} SNR={packet.snr:.1f}")
        
        # 标记接收成功
        packet.received_at_node[self.node_id] = True
        
        # ===== ADVERT 处理 (Mesh.cpp:231-268) =====
        if packet.payload_type == PayloadType.ADVERT:
            self._handle_advert_packet(packet)
            # ADVERT 仍要进行路由转发
        
        # ===== TRACE 处理 (Mesh.cpp:47-68) =====
        if packet.is_direct and packet.payload_type == PayloadType.TRACE:
            action = self._handle_trace_routing(packet)
            if action == 'retransmit':
                self._forward_trace_packet(packet)
            return  # TRACE 不走普通路由
        
        # 从洪泛包学习路径（直接路由路径发现）
        if packet.is_flood and packet.path_len > 0:
            self.learn_path(packet.orig_tx_node_id, packet.path, packet.snr)
        
        # 回调
        if self.on_message_received:
            self.on_message_received(self, packet)
        
        # 路由处理
        action = self._route_received_packet(packet)
        
        if action == 'retransmit':
            # 转发数据包
            self._forward_packet(packet)
    
    def _route_received_packet(self, packet: MeshCorePacket) -> str:
        """
        路由处理逻辑
        对应 Mesh::routeRecvPacket() 和直接路由处理
        
        Args:
            packet: 数据包
        
        Returns:
            动作: 'release', 'retransmit', 'hold'
        """
        if packet.is_marked_do_not_retransmit():
            return 'release'
        
        if packet.is_direct:
            # 直接路由处理
            return self._handle_direct_routing(packet)
        else:
            # 洪泛路由处理
            return self._handle_flood_routing(packet)
    
    def _handle_flood_routing(self, packet: MeshCorePacket) -> str:
        """
        处理洪泛路由
        对应 Mesh::routeRecvPacket() 中的洪泛逻辑
        
        使用泛洪优化器决定是否转发
        
        Args:
            packet: 数据包
        
        Returns:
            动作
        """
        # 检查路径长度限制
        if packet.path_len + 1 > self.config.MAX_PATH_SIZE:
            return 'release'
        
        # 检查跳数限制
        if packet.hop_limit <= 0:
            return 'release'
        
        # ===== 泛洪优化决策 =====
        metrics = RoutingMetrics(
            channel_utilization=self._get_channel_utilization(),
            snr=packet.snr,
            path_len=packet.path_len,
            hop_limit=packet.hop_limit,
            collision_rate=self._get_collision_rate(),
            neighbor_count=len(self.nodes_list) - 1
        )
        
        should_forward, prob = self.flood_optimizer.should_forward(metrics)
        self.flood_stats.record_decision(should_forward, prob)
        
        if not should_forward:
            if self.config.VERBOSE:
                print(f"[{self.env.now:.1f}] Node {self.node_id}: Flood suppressed "
                      f"(prob={prob:.2f}, util={metrics.channel_utilization:.2f})")
            return 'release'
        
        return 'retransmit'
    
    def _handle_direct_routing(self, packet: MeshCorePacket) -> str:
        """
        处理直接路由
        对应 Mesh::onRecvPacket() 中的直接路由逻辑
        
        Args:
            packet: 数据包
        
        Returns:
            动作
        """
        if packet.path_len == 0:
            # Zero-hop 包，已到达目的地
            return 'release'
        
        # 检查是否是下一跳
        # 使用 Identity 系统进行哈希匹配
        # 对应原始代码 Mesh.cpp:79-80:
        #   if (self_id.isHashMatch(pkt->path) && allowPacketForward(pkt))
        if packet.path_len > 0:
            next_hop_hash = packet.path[:1]  # PATH_HASH_SIZE = 1
            if self.self_id.is_hash_match(next_hop_hash):
                # 移除自己的哈希 (对应 removeSelfFromPath)
                packet.path = packet.path[1:]
                packet.path_len -= 1
                return 'retransmit'
        
        return 'release'
    
    def _forward_packet(self, packet: MeshCorePacket):
        """
        转发数据包
        
        Args:
            packet: 要转发的数据包
        """
        # 创建转发副本
        fwd_packet = packet.copy()
        fwd_packet.tx_node_id = self.node_id
        fwd_packet.hop_limit -= 1
        
        if fwd_packet.is_flood:
            # 洪泛转发：追加自己的哈希到路径
            # 对应原始代码 Mesh.cpp:328-329:
            #   packet->path_len += self_id.copyHashTo(&packet->path[packet->path_len]);
            self_hash = self.self_id.copy_hash_to()
            fwd_packet.path = fwd_packet.path + self_hash
            fwd_packet.path_len += len(self_hash)
            
            # 计算重传延迟
            # 使用优化器的延迟计算 (支持 SNR 加权)
            base_delay = get_retransmit_delay(fwd_packet.get_raw_length(), self.rng, self.config)
            
            # 使用收到包时的 metrics 来调整延迟
            # 注意: 这里我们需要收到时的 SNR，但 packet 对象可能已经被修改或我们需要原始 packet 的 SNR
            # fwd_packet 是 packet.copy()，且 packet 应该包含收到的 SNR
            # 为了计算正确，我们需要构建一个临时的 metrics
            metrics = RoutingMetrics(
                snr=fwd_packet.snr,  # 使用包携带的 SNR
                channel_utilization=self._get_channel_utilization(), # 当前利用率
            )
            
            delay = self.flood_optimizer.calculate_forward_delay(metrics, base_delay)
            
            # 计算优先级（越远的节点优先级越低）
            priority = fwd_packet.path_len
            
            # 加入发送队列
            scheduled_time = self.env.now + delay
            self.packet_queue.queue_outbound(fwd_packet, priority, scheduled_time)
        else:
            # 直接路由转发
            delay = get_direct_retransmit_delay(fwd_packet.get_raw_length(), self.rng, self.config)
            priority = 0  # 直接路由最高优先级
            
            scheduled_time = self.env.now + delay
            self.packet_queue.queue_outbound(fwd_packet, priority, scheduled_time)
        
        self.stats.packets_forwarded += 1
        
        if self.config.VERBOSE:
            route = "Flood" if fwd_packet.is_flood else "Direct"
            print(f"[{self.env.now:.1f}] Node {self.node_id}: Forward {route} "
                  f"from {packet.orig_tx_node_id} hop={fwd_packet.hop_limit}")
    
    def _find_node(self, node_id: int) -> Optional['MeshCoreNode']:
        """查找节点"""
        for node in self.nodes_list:
            if node.node_id == node_id:
                return node
        return None
    
    # ========== ADVERT 广告包支持 ==========
    
    def _handle_advert_packet(self, packet: MeshCorePacket):
        """
        处理 ADVERT 广告包
        对应 Mesh.cpp:231-268
        
        原始代码流程:
        1. 解析 pub_key, timestamp, signature, app_data
        2. 检查是否是自己的广告
        3. 验证签名
        4. 调用 onAdvertRecv 回调
        
        Args:
            packet: ADVERT 数据包
        """
        # 解析广告数据
        advert = AdvertData.from_payload(packet.payload)
        if advert is None:
            if self.config.VERBOSE:
                print(f"[{self.env.now:.1f}] Node {self.node_id}: Invalid ADVERT packet")
            return
        
        # 检查是否是自己的广告 (对应 self_id.matches(id.pub_key))
        if advert.pub_key == self.self_id.pub_key:
            if self.config.VERBOSE:
                print(f"[{self.env.now:.1f}] Node {self.node_id}: Received SELF advert, ignoring")
            return
        
        # 模拟中跳过签名验证
        # 原始代码: id.verify(signature, message, msg_len)
        
        if self.config.VERBOSE:
            print(f"[{self.env.now:.1f}] Node {self.node_id}: Received ADVERT from "
                  f"hash={advert.pub_key[:PATH_HASH_SIZE].hex().upper()} "
                  f"timestamp={advert.timestamp}")
        
        # 调用回调
        if self.on_advert_received:
            from .identity import Identity
            sender_identity = Identity(pub_key=advert.pub_key)
            self.on_advert_received(self, sender_identity, advert.timestamp, advert.app_data)
    
    def send_advert(self, app_data: bytes = b'', delay_millis: float = 0):
        """
        发送广告包
        对应 Mesh::createAdvert() + sendFlood()
        
        Args:
            app_data: 应用数据 (最大 32 字节)
            delay_millis: 发送延迟 (ms)
        """
        timestamp = int(self.env.now / 1000)  # 模拟时间戳
        
        packet = create_advert_packet(
            identity=self.self_id,
            timestamp=timestamp,
            app_data=app_data,
            hop_limit=self.hop_limit,
            tx_power=self.config.TX_POWER
        )
        
        # 计算空中时间
        packet.time_on_air = calculate_airtime(packet.get_raw_length(), self.config)
        packet.orig_tx_node_id = self.node_id
        packet.tx_node_id = self.node_id
        
        # 以洪泛模式发送
        self.send_flood(packet, delay_millis)
        
        if self.config.VERBOSE:
            print(f"[{self.env.now:.1f}] Node {self.node_id}: Sending ADVERT "
                  f"hash={self.self_id.copy_hash_to().hex().upper()}")
    
    # ========== TRACE 路径追踪支持 ==========
    
    def _handle_trace_routing(self, packet: MeshCorePacket) -> str:
        """
        处理 TRACE 包的路由
        对应 Mesh.cpp:47-68
        
        TRACE 包特殊逻辑:
        1. 检查 path_len < MAX_PATH_SIZE
        2. 解析 trace 数据
        3. 如果已到达目标路径末尾，调用 onTraceRecv
        4. 否则检查下一跳是否匹配自己，若是则追加 SNR 并转发
        
        Args:
            packet: TRACE 数据包
        
        Returns:
            'release' 或 'retransmit'
        """
        if packet.path_len >= self.config.MAX_PATH_SIZE:
            return 'release'
        
        # 解析 TRACE 数据
        trace = TraceData.from_payload(packet.payload, packet.path_len)
        if trace is None:
            return 'release'
        
        # 检查是否已到达目标路径末尾
        # 原始代码: if (pkt->path_len >= len)
        if packet.path_len >= len(trace.target_path):
            # TRACE 已完成，调用回调
            if self.config.VERBOSE:
                print(f"[{self.env.now:.1f}] Node {self.node_id}: TRACE completed "
                      f"tag={trace.tag} path_len={packet.path_len}")
            
            if self.on_trace_completed:
                self.on_trace_completed(
                    self, 
                    trace.tag, 
                    trace.auth_code, 
                    packet.path,  # SNR 列表
                    trace.target_path
                )
            return 'release'
        
        # 检查下一跳是否匹配自己
        next_hop_hash = trace.get_next_hop_hash(packet.path_len)
        if next_hop_hash and self.self_id.is_hash_match(next_hop_hash):
            # 匹配！追加 SNR 到 path 并转发
            return 'retransmit'
        
        return 'release'
    
    def _forward_trace_packet(self, packet: MeshCorePacket):
        """
        转发 TRACE 包，追加 SNR
        对应 Mesh.cpp:60-65
        
        原始代码:
            pkt->path[pkt->path_len] = (int8_t)(pkt->getSNR()*4);
            pkt->path_len += PATH_HASH_SIZE;
            return ACTION_RETRANSMIT_DELAYED(5, d);
        
        Args:
            packet: TRACE 数据包
        """
        fwd_packet = packet.copy()
        fwd_packet.tx_node_id = self.node_id
        
        # 追加 SNR*4 到 path (不是哈希!)
        snr_byte = int(packet.snr * 4) & 0xFF
        if snr_byte > 127:
            snr_byte = snr_byte - 256  # 转为有符号
        snr_byte = snr_byte & 0xFF  # 转回无符号存储
        
        fwd_packet.path = fwd_packet.path + bytes([snr_byte])
        fwd_packet.path_len += PATH_HASH_SIZE
        
        # 计算延迟
        delay = get_direct_retransmit_delay(fwd_packet.get_raw_length(), self.rng, self.config)
        priority = 5  # TRACE 优先级
        
        scheduled_time = self.env.now + delay
        self.packet_queue.queue_outbound(fwd_packet, priority, scheduled_time)
        
        self.stats.packets_forwarded += 1
        
        if self.config.VERBOSE:
            print(f"[{self.env.now:.1f}] Node {self.node_id}: Forward TRACE "
                  f"SNR={packet.snr:.1f} path_len={fwd_packet.path_len}")
    
    def create_trace(self, target_path: bytes, tag: int = None, 
                     delay_millis: float = 0) -> Optional[MeshCorePacket]:
        """
        创建并发送 TRACE 包
        对应 Mesh::createTrace() + sendDirect()
        
        Args:
            target_path: 要追踪的目标路径 (节点哈希列表)
            tag: 追踪标识 (None 则自动生成)
            delay_millis: 发送延迟 (ms)
        
        Returns:
            创建的 TRACE 数据包
        """
        if tag is None:
            tag = self.rng.next_int(0, 0xFFFFFFFF)
        
        auth_code = self.rng.next_int(0, 0xFFFFFFFF)
        
        packet = create_trace_packet(
            tag=tag,
            auth_code=auth_code,
            target_path=target_path,
            hop_limit=self.hop_limit,
            tx_power=self.config.TX_POWER
        )
        
        # 计算空中时间
        packet.time_on_air = calculate_airtime(packet.get_raw_length(), self.config)
        packet.orig_tx_node_id = self.node_id
        packet.tx_node_id = self.node_id
        
        # 标记为已发送
        self.has_seen(packet)
        
        # 加入发送队列 (TRACE 以直接路由发送，但初始 path_len=0)
        priority = 5
        scheduled_time = self.env.now + delay_millis
        self.packet_queue.queue_outbound(packet, priority, scheduled_time)
        
        if self.config.VERBOSE:
            print(f"[{self.env.now:.1f}] Node {self.node_id}: Creating TRACE "
                  f"tag={tag} target_len={len(target_path)}")
        
        return packet
    
    def _check_implicit_ack(self, pkt_hash: bytes, snr: float):
        """
        检查隐式确认
        如果在发送队列中找到具有相同哈希的数据包，则将其移除（抑制发送）
        """
        # 只有在开启优化时才启用
        if self.flood_optimizer.optimization == FloodOptimization.NONE:
            return

        # 遍历队列寻找匹配 (倒序遍历以便删除)
        queue = self.packet_queue.outbound_queue
        for i in range(len(queue) - 1, -1, -1):
            scheduled_time, priority, packet = queue[i]
            
            # 使用 calculate_hash 对比
            if packet.calculate_hash() == pkt_hash:
                # 找到匹配！
                
                # 可选: 检查 SNR，如果收到的信号太弱，可能不抑制？
                # 目前策略: 只要听到邻居转发了，就抑制自己，节省信道
                
                del queue[i]
                self.flood_stats.suppressed_forwards += 1
                
                if self.config.VERBOSE:
                    print(f"[{self.env.now:.1f}] Node {self.node_id}: Implicit ACK suppressed packet "
                          f"(SNR={snr:.1f})")
                return

    # ========== 辅助方法 ==========
    
    def _get_channel_utilization(self) -> float:
        """
        计算当前信道利用率
        
        Returns:
            信道利用率 (0-1)
        """
        if self.env.now <= 0:
            return 0.0
        # 基于发送时间占总时间的比例
        return min(1.0, self.stats.total_tx_time / self.env.now)
    
    def _get_collision_rate(self) -> float:
        """
        计算碰撞率
        
        Returns:
            碰撞率 (0-1)
        """
        total_rx_attempts = self.stats.packets_received + self.stats.packets_collided
        if total_rx_attempts <= 0:
            return 0.0
        return self.stats.packets_collided / total_rx_attempts
    
    def get_flood_stats(self) -> dict:
        """
        获取泛洪优化统计信息
        
        Returns:
            统计字典
        """
        return {
            'total_decisions': self.flood_stats.total_forward_decisions,
            'actual_forwards': self.flood_stats.actual_forwards,
            'suppressed': self.flood_stats.suppressed_forwards,
            'forward_rate': self.flood_stats.forward_rate,
            'suppression_rate': self.flood_stats.suppression_rate,
            'avg_forward_prob': self.flood_stats.avg_forward_prob,
        }

