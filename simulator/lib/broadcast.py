"""
MeshCore 广播管道模块
使用 SimPy 实现节点间的无线广播通信
对应 discrete_event.py 中的 BroadcastPipe
"""
import simpy
from typing import List, Optional, Callable
from .packet import MeshCorePacket
from .config import MeshCoreConfig


class BroadcastPipe:
    """
    广播管道：模拟无线广播信道
    
    当一个节点发送数据包时，所有其他节点都会收到一个事件。
    使用 SimPy 的 Store 来实现异步消息传递。
    """
    
    def __init__(self, env: simpy.Environment, config: MeshCoreConfig = None):
        """
        初始化广播管道
        
        Args:
            env: SimPy 环境
            config: 配置对象
        """
        self.env = env
        self.config = config or MeshCoreConfig()
        self.pipes: List[simpy.Store] = []
        self.node_ids: List[int] = []
        
        # 统计
        self.total_transmissions = 0
    
    def register_node(self, node_id: int) -> simpy.Store:
        """
        为新节点注册一个接收管道
        
        Args:
            node_id: 节点 ID
        
        Returns:
            该节点的接收管道 (SimPy Store)
        """
        pipe = simpy.Store(self.env)
        self.pipes.append(pipe)
        self.node_ids.append(node_id)
        return pipe
    
    def get_output_conn(self, node_id: int) -> simpy.Store:
        """
        获取指定节点的接收管道
        
        Args:
            node_id: 节点 ID
        
        Returns:
            该节点的接收管道
        """
        try:
            idx = self.node_ids.index(node_id)
            return self.pipes[idx]
        except ValueError:
            return self.register_node(node_id)
    
    def broadcast(self, packet: MeshCorePacket, sender_id: int):
        """
        广播数据包给所有节点
        
        这个方法会立即将数据包发送到所有节点的接收管道。
        物理层的传播延迟和 RSSI 计算由节点自己处理。
        
        Args:
            packet: 要广播的数据包
            sender_id: 发送者节点 ID
        """
        self.total_transmissions += 1
        packet.start_time = self.env.now
        packet.tx_node_id = sender_id
        
        # 发送给所有节点（包括发送者自己，由接收方过滤）
        for i, pipe in enumerate(self.pipes):
            # 创建数据包副本，因为每个节点可能有不同的接收状态
            pkt_copy = packet.copy()
            pkt_copy.start_time = self.env.now
            pipe.put(pkt_copy)
    
    def broadcast_with_delay(self, packet: MeshCorePacket, sender_id: int):
        """
        广播数据包，并在空中时间后再次通知（接收完成事件）
        
        这实现了两阶段通知：
        1. 立即通知：接收开始
        2. 延迟通知：接收完成
        
        Args:
            packet: 要广播的数据包
            sender_id: 发送者节点 ID
        """
        # 立即广播（接收开始）
        self.broadcast(packet, sender_id)
        
        # 启动延迟广播进程（接收完成）
        self.env.process(self._delayed_broadcast(packet, sender_id))
    
    def _delayed_broadcast(self, packet: MeshCorePacket, sender_id: int):
        """
        延迟广播进程：在空中时间后发送接收完成通知
        """
        yield self.env.timeout(packet.time_on_air)
        
        # 发送接收完成事件（标记为完成）
        for i, pipe in enumerate(self.pipes):
            # 创建一个标记为"完成"的副本
            pkt_copy = packet.copy()
            pkt_copy._reception_complete = True
            pipe.put(pkt_copy)


class PacketQueue:
    """
    数据包队列管理
    对应 MeshCore 的 PacketManager
    实现优先级队列和调度时间管理
    """
    
    def __init__(self, env: simpy.Environment, max_size: int = 32):
        """
        初始化数据包队列
        
        Args:
            env: SimPy 环境
            max_size: 最大队列大小
        """
        self.env = env
        self.max_size = max_size
        self.outbound_queue: List[tuple] = []  # (scheduled_time, priority, packet)
        self.inbound_queue: List[tuple] = []   # (scheduled_time, packet)
    
    def queue_outbound(self, packet: MeshCorePacket, priority: int, scheduled_time: float):
        """
        将数据包加入发送队列
        
        Args:
            packet: 数据包
            priority: 优先级 (0 = 最高)
            scheduled_time: 计划发送时间
        """
        if len(self.outbound_queue) >= self.max_size:
            return False
        
        self.outbound_queue.append((scheduled_time, priority, packet))
        # 按 (scheduled_time, priority) 排序
        self.outbound_queue.sort(key=lambda x: (x[0], x[1]))
        return True
    
    def get_next_outbound(self) -> Optional[MeshCorePacket]:
        """
        获取下一个可发送的数据包
        
        Returns:
            数据包，如果没有则返回 None
        """
        now = self.env.now
        
        for i, (scheduled_time, priority, packet) in enumerate(self.outbound_queue):
            if scheduled_time <= now:
                self.outbound_queue.pop(i)
                return packet
        
        return None
    
    def get_outbound_count(self) -> int:
        """获取当前可发送的数据包数量"""
        now = self.env.now
        return sum(1 for t, p, pkt in self.outbound_queue if t <= now)
    
    def queue_inbound(self, packet: MeshCorePacket, scheduled_time: float):
        """
        将数据包加入延迟接收队列
        
        Args:
            packet: 数据包
            scheduled_time: 计划处理时间
        """
        self.inbound_queue.append((scheduled_time, packet))
        self.inbound_queue.sort(key=lambda x: x[0])
    
    def get_next_inbound(self) -> Optional[MeshCorePacket]:
        """
        获取下一个可处理的入站数据包
        
        Returns:
            数据包，如果没有则返回 None
        """
        now = self.env.now
        
        if self.inbound_queue and self.inbound_queue[0][0] <= now:
            return self.inbound_queue.pop(0)[1]
        
        return None
