#!/usr/bin/env python3
"""
MeshCore 离散事件模拟器入口脚本
"""
import argparse
import random
import simpy
from typing import List
import os
import sys

# 添加lib目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib.config import MeshCoreConfig
from lib.node import MeshCoreNode, NodeStats
from lib.broadcast import BroadcastPipe
from lib.packet import MeshCorePacket


class SimulationStats:
    """仿真统计汇总"""
    
    def __init__(self):
        self.total_messages_generated = 0
        self.total_messages_delivered = 0
        self.total_packets_sent = 0
        self.total_packets_received = 0
        self.total_packets_forwarded = 0
        self.total_collisions = 0
        self.total_weak_signal = 0
        self.total_duplicates = 0
        self.total_channel_busy = 0
        self.total_tx_time = 0.0
        self.total_rx_time = 0.0
        self.delivery_times: List[float] = []
        
        # 泛洪优化统计
        self.flood_total_decisions = 0
        self.flood_actual_forwards = 0
        self.flood_suppressed = 0
        self.flood_avg_prob = 0.0
    
    def aggregate_from_nodes(self, nodes: List[MeshCoreNode]):
        """从节点列表汇总统计"""
        for node in nodes:
            self.total_messages_generated += node.stats.messages_generated
            self.total_messages_delivered += node.stats.messages_delivered
            self.total_packets_sent += node.stats.packets_sent
            self.total_packets_received += node.stats.packets_received
            self.total_packets_forwarded += node.stats.packets_forwarded
            self.total_collisions += node.stats.packets_collided
            self.total_weak_signal += node.stats.packets_weak_signal
            self.total_duplicates += node.stats.packets_duplicate
            self.total_channel_busy += node.stats.channel_busy_count
            self.total_tx_time += node.stats.total_tx_time
            self.total_rx_time += node.stats.total_rx_time
            
            # 汇总泛洪优化统计
            flood_stats = node.get_flood_stats()
            self.flood_total_decisions += flood_stats['total_decisions']
            self.flood_actual_forwards += flood_stats['actual_forwards']
            self.flood_suppressed += flood_stats['suppressed']
    
    def print_report(self, sim_time: float, n_nodes: int = 0):
        """打印统计报告"""
        print("\n" + "=" * 60)
        print("仿真统计报告")
        print("=" * 60)
        
        print(f"\n仿真时长: {sim_time:.1f} ms ({sim_time/1000:.1f} 秒)")
        
        print(f"\n--- 消息统计 ---")
        print(f"  生成消息数: {self.total_messages_generated}")
        print(f"  投递消息数: {self.total_messages_delivered}")
        if self.total_messages_generated > 0:
            delivery_rate = self.total_messages_delivered / self.total_messages_generated * 100
            print(f"  投递率: {delivery_rate:.1f}%")
        
        print(f"\n--- 数据包统计 ---")
        print(f"  发送包数: {self.total_packets_sent}")
        print(f"  接收包数: {self.total_packets_received}")
        print(f"  转发包数: {self.total_packets_forwarded}")
        
        print(f"\n--- 丢包分析 ---")
        print(f"  碰撞丢包: {self.total_collisions}")
        print(f"  弱信号丢包: {self.total_weak_signal}")
        print(f"  重复包过滤: {self.total_duplicates}")
        print(f"  信道忙次数: {self.total_channel_busy}")
        
        total_lost = self.total_collisions + self.total_weak_signal
        if self.total_packets_sent > 0:
            loss_rate = total_lost / (self.total_packets_sent * max(n_nodes - 1, 1)) * 100
            print(f"  总丢包率: {loss_rate:.2f}%")
        
        print(f"\n--- 信道利用 ---")
        print(f"  总发送时间: {self.total_tx_time:.1f} ms")
        print(f"  总接收时间: {self.total_rx_time:.1f} ms")
        if sim_time > 0 and n_nodes > 0:
            # 计算信道利用率 (每个节点的发送时间 / 仿真时间)
            channel_util = (self.total_tx_time / n_nodes) / sim_time * 100
            print(f"  平均信道利用率: {channel_util:.1f}%")
            if channel_util > 100:
                print(f"  ⚠️ 警告: 信道过载 ({channel_util:.0f}%)")
        
        if self.delivery_times:
            avg_delay = sum(self.delivery_times) / len(self.delivery_times)
            print(f"\n--- 延迟统计 ---")
            print(f"  平均延迟: {avg_delay:.1f} ms")
            print(f"  最小延迟: {min(self.delivery_times):.1f} ms")
            print(f"  最大延迟: {max(self.delivery_times):.1f} ms")
        
        # 网络健康评估
        print(f"\n--- 网络健康状态 ---")
        health_score = 100
        issues = []
        
        if self.total_collisions > self.total_packets_received * 0.1:
            health_score -= 30
            issues.append("高碰撞率")
        
        if self.total_channel_busy > self.total_packets_sent * 0.5:
            health_score -= 20
            issues.append("信道拥塞")
        
        if n_nodes > 0 and sim_time > 0:
            channel_util = (self.total_tx_time / n_nodes) / sim_time * 100
            if channel_util > 100:
                health_score -= 40
                issues.append("信道过载")
        
        if self.total_messages_generated > 0:
            send_rate = self.total_packets_sent / self.total_messages_generated
            if send_rate < 0.5:
                health_score -= 30
                issues.append("消息积压")
        
        health_score = max(0, health_score)
        
        if health_score >= 80:
            status = "✅ 健康"
        elif health_score >= 50:
            status = "⚠️ 警告"
        else:
            status = "🔴 塌陷"
        
        print(f"  健康评分: {health_score}/100 {status}")
        if issues:
            print(f"  问题: {', '.join(issues)}")
        
        # 泛洪优化统计
        if self.flood_total_decisions > 0:
            print(f"\n--- 泛洪优化统计 ---")
            print(f"  转发决策次数: {self.flood_total_decisions}")
            print(f"  实际转发次数: {self.flood_actual_forwards}")
            print(f"  抑制转发次数: {self.flood_suppressed}")
            suppression_rate = self.flood_suppressed / self.flood_total_decisions * 100
            print(f"  转发抑制率: {suppression_rate:.1f}%")
        
        print("\n" + "=" * 60)


def create_nodes_grid(env: simpy.Environment, 
                      bc_pipe: BroadcastPipe,
                      config: MeshCoreConfig,
                      n_nodes: int) -> List[MeshCoreNode]:
    """
    创建网格布局的节点
    
    Args:
        env: SimPy 环境
        bc_pipe: 广播管道
        config: 配置
        n_nodes: 节点数量
    
    Returns:
        节点列表
    """
    nodes = []
    
    # 计算网格大小
    import math
    grid_size = math.ceil(math.sqrt(n_nodes))
    spacing = config.AREA_SIZE / (grid_size + 1)
    
    for i in range(n_nodes):
        row = i // grid_size
        col = i % grid_size
        x = (col + 1) * spacing
        y = (row + 1) * spacing
        
        node = MeshCoreNode(
            env=env,
            node_id=i,
            x=x,
            y=y,
            bc_pipe=bc_pipe,
            config=config,
            nodes_list=nodes,
            enable_message_gen=True
        )
        nodes.append(node)
    
    # 更新每个节点的节点列表引用
    for node in nodes:
        node.nodes_list = nodes
    
    return nodes


def create_nodes_random(env: simpy.Environment, 
                        bc_pipe: BroadcastPipe,
                        config: MeshCoreConfig,
                        n_nodes: int) -> List[MeshCoreNode]:
    """
    创建随机分布的节点
    
    Args:
        env: SimPy 环境
        bc_pipe: 广播管道
        config: 配置
        n_nodes: 节点数量
    
    Returns:
        节点列表
    """
    nodes = []
    rng = random.Random(config.SEED)
    
    for i in range(n_nodes):
        x = rng.uniform(0, config.AREA_SIZE)
        y = rng.uniform(0, config.AREA_SIZE)
        
        node = MeshCoreNode(
            env=env,
            node_id=i,
            x=x,
            y=y,
            bc_pipe=bc_pipe,
            config=config,
            nodes_list=nodes,
            enable_message_gen=True
        )
        nodes.append(node)
    
    # 更新每个节点的节点列表引用
    for node in nodes:
        node.nodes_list = nodes
    
    return nodes


def create_nodes_linear(env: simpy.Environment, 
                        bc_pipe: BroadcastPipe,
                        config: MeshCoreConfig,
                        n_nodes: int,
                        spacing: float = 2000) -> List[MeshCoreNode]:
    """
    创建线性布局的节点（用于多跳测试）
    
    Args:
        env: SimPy 环境
        bc_pipe: 广播管道
        config: 配置
        n_nodes: 节点数量
        spacing: 节点间距 (m)
    
    Returns:
        节点列表
    """
    nodes = []
    
    for i in range(n_nodes):
        x = i * spacing + spacing
        y = config.AREA_SIZE / 2
        
        node = MeshCoreNode(
            env=env,
            node_id=i,
            x=x,
            y=y,
            bc_pipe=bc_pipe,
            config=config,
            nodes_list=nodes,
            enable_message_gen=(i == 0)  # 只有第一个节点生成消息
        )
        nodes.append(node)
    
    # 更新每个节点的节点列表引用
    for node in nodes:
        node.nodes_list = nodes
    
    return nodes


def run_simulation(config: MeshCoreConfig, 
                   layout: str = 'grid',
                   routing_mode: str = 'flood') -> SimulationStats:
    """
    运行仿真
    
    Args:
        config: 配置
        layout: 节点布局 ('grid', 'random', 'linear')
        routing_mode: 路由模式 ('flood', 'direct', 'hybrid')
    
    Returns:
        统计结果
    """
    print(f"初始化仿真...")
    print(f"  节点数: {config.NR_NODES}")
    print(f"  区域大小: {config.AREA_SIZE} m")
    print(f"  仿真时长: {config.SIM_TIME} ms")
    print(f"  布局: {layout}")
    print(f"  路由模式: {routing_mode}")
    
    # 创建 SimPy 环境
    env = simpy.Environment()
    
    # 创建广播管道
    bc_pipe = BroadcastPipe(env, config)
    
    # 创建节点
    if layout == 'grid':
        nodes = create_nodes_grid(env, bc_pipe, config, config.NR_NODES)
    elif layout == 'random':
        nodes = create_nodes_random(env, bc_pipe, config, config.NR_NODES)
    elif layout == 'linear':
        nodes = create_nodes_linear(env, bc_pipe, config, config.NR_NODES)
    else:
        raise ValueError(f"未知布局: {layout}")
    
    # 设置路由模式
    for node in nodes:
        node.set_routing_mode(routing_mode)
    
    print(f"\n节点位置:")
    for node in nodes:
        print(f"  Node {node.node_id}: ({node.x:.0f}, {node.y:.0f})")
    
    # 运行仿真
    print(f"\n开始仿真...")
    env.run(until=config.SIM_TIME)
    print(f"仿真结束")
    
    # 汇总统计
    stats = SimulationStats()
    stats.aggregate_from_nodes(nodes)
    
    return stats


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='MeshCore 离散事件模拟器',
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    
    parser.add_argument('--nodes', '-n', type=int, default=5,
                        help='节点数量')
    parser.add_argument('--time', '-t', type=int, default=60000,
                        help='仿真时长 (ms)')
    parser.add_argument('--area', '-a', type=int, default=10000,
                        help='区域大小 (m)')
    parser.add_argument('--period', '-p', type=int, default=30000,
                        help='消息生成间隔 (ms)')
    parser.add_argument('--layout', '-l', choices=['grid', 'random', 'linear'],
                        default='grid', help='节点布局')
    parser.add_argument('--seed', '-s', type=int, default=None,
                        help='随机种子')
    parser.add_argument('--hop-limit', type=int, default=3,
                        help='最大跳数')
    parser.add_argument('--sf', type=int, default=10,
                        help='扩频因子')
    parser.add_argument('--tx-power', type=float, default=22.0,
                        help='发射功率 (dBm)')
    parser.add_argument('--quiet', '-q', action='store_true',
                        help='安静模式')
    parser.add_argument('--routing', '-r', choices=['flood', 'direct', 'hybrid'],
                        default='flood', help='路由模式')
    parser.add_argument('--flood-opt', '-f', 
                        choices=['none', 'probabilistic', 'congestion', 'snr_weighted', 'gossip', 'smart'],
                        default='smart', help='泛洪优化策略')
    parser.add_argument('--forward-prob', type=float, default=0.8,
                        help='基础转发概率 (0-1)')
    parser.add_argument('--config', '-c', type=str, default=None,
                        help='配置文件路径 (YAML)')
    
    args = parser.parse_args()
    
    # 加载或创建配置
    if args.config:
        config = MeshCoreConfig.from_yaml(args.config)
    else:
        config = MeshCoreConfig()
    
    # 命令行参数覆盖
    config.NR_NODES = args.nodes
    config.SIM_TIME = args.time
    config.AREA_SIZE = args.area
    config.MESSAGE_PERIOD = args.period
    config.SEED = args.seed
    config.HOP_LIMIT = args.hop_limit
    config.SPREADING_FACTOR = args.sf
    config.TX_POWER = args.tx_power
    config.VERBOSE = not args.quiet
    config.FLOOD_OPTIMIZATION = args.flood_opt
    config.BASE_FORWARD_PROB = args.forward_prob
    
    # 运行仿真
    stats = run_simulation(config, args.layout, args.routing)
    
    # 打印报告
    stats.print_report(config.SIM_TIME, config.NR_NODES)
    
    return 0


if __name__ == '__main__':
    sys.exit(main())
