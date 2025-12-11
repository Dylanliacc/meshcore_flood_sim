#!/usr/bin/env python3
"""
MeshCore 混合网络节点容量计算器

计算在"既发送又转发"的网络中，理论上最大能支持多少个节点。

参考因素：
1. LoRa 空中时间 (Time on Air)
2. 占空比限制 (Duty Cycle)
3. 消息发送频率
4. 转发带来的额外开销
"""

import math

# ================================
# LoRa 参数 (MeshCore 默认配置)
# ================================
FREQUENCY = 915.0      # MHz
BANDWIDTH = 250.0      # kHz
SPREADING_FACTOR = 10  # SF10
CODING_RATE = 5        # 4/5

# 数据包参数
PREAMBLE_LENGTH = 8    # 符号
HEADER_MODE = True     # 显式头模式
CRC_ENABLED = True     # CRC 使能
PAYLOAD_SIZE = 50      # 典型消息大小 (字节)

# 网络参数
# MeshCore 使用 airtime budget 而非严格占空比
# 默认 airtime_factor = 1.0, 意味着可以持续发送
# 但实际中建议保持较低的信道占用率以避免碰撞
DUTY_CYCLE = 0.10      # 目标占空比 (10% - 更合理的估计)
MSG_INTERVAL_SEC = 300 # 每个节点平均发消息间隔 (5分钟 - 正常聊天频率)
MAX_HOPS = 8           # 最大转发跳数
AVG_HOPS = 2           # 平均转发跳数 (小型网络)

# ================================
# 计算函数
# ================================

def calc_symbol_time_ms(sf, bw_khz):
    """计算单个符号的时间 (毫秒)"""
    return (2 ** sf) / bw_khz

def calc_time_on_air_ms(payload_bytes, sf, bw_khz, cr, preamble_len, explicit_header, crc):
    """
    计算 LoRa 数据包的空中时间 (毫秒)
    参考: Semtech LoRa Modem Designer's Guide
    """
    # 符号时间
    t_sym = calc_symbol_time_ms(sf, bw_khz)
    
    # 前导时间
    t_preamble = (preamble_len + 4.25) * t_sym
    
    # 低数据率优化 (当 SF >= 11 且 BW = 125kHz 时启用)
    de = 1 if (sf >= 11 and bw_khz == 125) else 0
    
    # 计算有效负载符号数
    h = 0 if explicit_header else 1
    crc_val = 1 if crc else 0
    
    numerator = 8 * payload_bytes - 4 * sf + 28 + 16 * crc_val - 20 * h
    denominator = 4 * (sf - 2 * de)
    
    n_payload = 8 + max(math.ceil(numerator / denominator) * (cr), 0)
    
    # 总空中时间
    t_payload = n_payload * t_sym
    t_packet = t_preamble + t_payload
    
    return t_packet

def calc_max_nodes():
    """计算最大节点数"""
    
    print("=" * 60)
    print("MeshCore 混合网络节点容量分析")
    print("=" * 60)
    
    # 计算空中时间
    toa_ms = calc_time_on_air_ms(
        PAYLOAD_SIZE, SPREADING_FACTOR, BANDWIDTH, 
        CODING_RATE, PREAMBLE_LENGTH, HEADER_MODE, CRC_ENABLED
    )
    
    print(f"\n📡 LoRa 参数:")
    print(f"   频率: {FREQUENCY} MHz")
    print(f"   带宽: {BANDWIDTH} kHz")
    print(f"   扩频因子: SF{SPREADING_FACTOR}")
    print(f"   编码率: 4/{CODING_RATE}")
    print(f"   有效载荷: {PAYLOAD_SIZE} 字节")
    
    print(f"\n⏱️  空中时间:")
    print(f"   单包空中时间: {toa_ms:.2f} ms")
    
    # 计算占空比限制下的最大发送能力
    period_sec = 1.0  # 1秒周期
    max_air_time_per_sec = period_sec * 1000 * DUTY_CYCLE  # ms
    max_packets_per_sec = max_air_time_per_sec / toa_ms
    
    print(f"\n📊 占空比分析 (限制: {DUTY_CYCLE*100}%):")
    print(f"   每秒最大空中时间: {max_air_time_per_sec:.2f} ms")
    print(f"   每秒最大发包数: {max_packets_per_sec:.2f}")
    
    # 考虑转发开销
    # 在混合网络中，每条消息平均会被转发 AVG_HOPS 次
    amplification_factor = 1 + AVG_HOPS  # 原始消息 + 转发
    
    print(f"\n🔄 转发开销:")
    print(f"   最大跳数: {MAX_HOPS}")
    print(f"   平均跳数: {AVG_HOPS}")
    print(f"   放大因子: {amplification_factor}x (1条消息 → {amplification_factor}次空口传输)")
    
    # 计算单个节点的信道占用
    # 每个节点：发送自己的消息 + 转发其他节点的消息
    packets_per_node_per_sec = 1.0 / MSG_INTERVAL_SEC  # 自己发送的消息
    
    # 每个节点还需要转发其他节点的消息
    # 假设网络均匀分布，每个节点平均转发 (N-1) / MAX_HOPS 条消息
    
    print(f"\n💬 消息频率:")
    print(f"   每节点发送间隔: {MSG_INTERVAL_SEC} 秒")
    print(f"   每节点发送速率: {packets_per_node_per_sec*60:.2f} msg/min")
    
    # 方法1: 简单模型 (不考虑具体路由)
    # 每条消息占用信道时间 = toa_ms * amplification_factor
    effective_toa_per_msg = toa_ms * amplification_factor
    max_msgs_per_sec = max_air_time_per_sec / effective_toa_per_msg
    max_nodes_simple = max_msgs_per_sec * MSG_INTERVAL_SEC
    
    print(f"\n📈 最大节点数估算:")
    print(f"\n   【模型1: 简单放大模型】")
    print(f"   每条消息有效空中时间: {effective_toa_per_msg:.2f} ms")
    print(f"   每秒可支持消息数: {max_msgs_per_sec:.4f}")
    print(f"   最大节点数: {int(max_nodes_simple)}")
    
    # 方法2: 考虑碰撞和信道接入
    # ALOHA 协议最大利用率约 18% (纯 ALOHA) 或 37% (有时隙)
    # MeshCore 使用听前发机制，效率更高，假设 50%
    channel_efficiency = 0.50
    max_nodes_with_collision = max_nodes_simple * channel_efficiency
    
    print(f"\n   【模型2: 考虑碰撞 (效率{channel_efficiency*100}%)】")
    print(f"   最大节点数: {int(max_nodes_with_collision)}")
    
    # 方法3: 考虑实际转发概率
    # 不是每个节点都需要转发每条消息
    # 只有路径上的节点才需要转发
    # 假设每条消息平均只有 AVG_HOPS 个节点参与转发
    forwarding_ratio = AVG_HOPS / max(1, max_nodes_with_collision)
    actual_amplification = 1 + AVG_HOPS  # 发送+转发
    
    print(f"\n   【模型3: 考虑稀疏转发】")
    print(f"   每节点转发参与率: ~{forwarding_ratio*100:.2f}%")
    
    # 更精确的计算
    # 总信道容量 = max_air_time_per_sec
    # 每个节点消耗 = (发送 + 转发) * toa_ms
    # 发送 = 1/MSG_INTERVAL_SEC 消息/秒
    # 转发 = (N-1)/MSG_INTERVAL_SEC * (转发参与率) 消息/秒
    
    # 简化公式: N * (1 + alpha*(N-1)) * toa_ms / MSG_INTERVAL_SEC <= max_air_time_per_sec
    # 其中 alpha = AVG_HOPS / (预期节点数)
    
    # 使用迭代求解
    for n in range(1, 1000):
        alpha = AVG_HOPS / max(n, 1) * 0.5  # 只有部分节点在路径上
        total_msgs_per_sec = n * (1 + alpha * (n - 1)) / MSG_INTERVAL_SEC
        total_air_time = total_msgs_per_sec * toa_ms
        
        if total_air_time > max_air_time_per_sec * channel_efficiency:
            max_nodes_iterative = n - 1
            break
    else:
        max_nodes_iterative = 999
    
    print(f"   最大节点数 (迭代法): {max_nodes_iterative}")
    
    # 最终结论
    print("\n" + "=" * 60)
    print("📋 结论")
    print("=" * 60)
    
    conservative = int(min(max_nodes_with_collision, max_nodes_iterative) * 0.7)
    optimistic = int(max(max_nodes_simple, max_nodes_iterative))
    
    print(f"\n   🔴 保守估计 (考虑碰撞/干扰): {conservative} 节点")
    print(f"   🟡 中等估计: {int(max_nodes_with_collision)} 节点")
    print(f"   🟢 乐观估计 (理想条件): {optimistic} 节点")
    
    print(f"\n   💡 建议:")
    print(f"      - 家庭/小型场景 (< 10 节点): ✅ 完全没问题")
    print(f"      - 中型场景 (10-30 节点): ✅ 可行，建议降低消息频率")
    print(f"      - 大型场景 (> 50 节点): ⚠️ 需要分区或使用专用中继器")
    
    # 灵敏度分析
    print("\n" + "=" * 60)
    print("🔧 参数灵敏度分析")
    print("=" * 60)
    
    print(f"\n   如果将消息间隔从 {MSG_INTERVAL_SEC}s 增加到 {MSG_INTERVAL_SEC*2}s:")
    print(f"   → 节点容量可增加约 2x")
    
    print(f"\n   如果使用更低的 SF (SF{SPREADING_FACTOR} → SF7):")
    toa_sf7 = calc_time_on_air_ms(PAYLOAD_SIZE, 7, BANDWIDTH, CODING_RATE, PREAMBLE_LENGTH, HEADER_MODE, CRC_ENABLED)
    print(f"   → 空中时间从 {toa_ms:.1f}ms 降至 {toa_sf7:.1f}ms")
    print(f"   → 节点容量可增加约 {toa_ms/toa_sf7:.1f}x")
    
    return {
        'toa_ms': toa_ms,
        'max_nodes_simple': int(max_nodes_simple),
        'max_nodes_conservative': conservative,
        'max_nodes_optimistic': optimistic
    }

if __name__ == "__main__":
    result = calc_max_nodes()
