"""
MeshCore 物理层模拟模块
实现 LoRa 传播模型、空中时间计算和碰撞检测
"""
import math
from typing import List, Tuple, Optional
from .config import MeshCoreConfig


def calculate_path_loss(distance: float, config: MeshCoreConfig = None) -> float:
    """
    计算路径损耗 (dB)
    使用 Log-Distance 模型: PL = PL0 + 10 * gamma * log10(d / d0)
    
    Args:
        distance: 发送者和接收者之间的距离 (m)
        config: 配置对象
    
    Returns:
        路径损耗 (dB)
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    if distance <= 0:
        return 0.0
    
    if distance < config.PATH_LOSS_REF_DIST:
        distance = config.PATH_LOSS_REF_DIST
    
    path_loss = config.PATH_LOSS_REF_LOSS + \
                10 * config.PATH_LOSS_EXPONENT * math.log10(distance / config.PATH_LOSS_REF_DIST)
    
    return path_loss


def calculate_rssi(tx_power: float, distance: float, config: MeshCoreConfig = None) -> float:
    """
    计算接收信号强度 (dBm)
    RSSI = TxPower - PathLoss
    
    Args:
        tx_power: 发射功率 (dBm)
        distance: 距离 (m)
        config: 配置对象
    
    Returns:
        RSSI (dBm)
    """
    path_loss = calculate_path_loss(distance, config)
    return tx_power - path_loss


def calculate_snr(rssi: float, config: MeshCoreConfig = None) -> float:
    """
    计算信噪比 (dB)
    SNR = RSSI - NoiseFloor
    
    Args:
        rssi: 接收信号强度 (dBm)
        config: 配置对象
    
    Returns:
        SNR (dB)
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    return rssi - config.NOISE_FLOOR


def can_receive(rssi: float, config: MeshCoreConfig = None) -> bool:
    """
    判断是否能接收数据包 (信号强度是否超过灵敏度)
    
    Args:
        rssi: 接收信号强度 (dBm)
        config: 配置对象
    
    Returns:
        是否可以接收
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    return rssi >= config.SENSITIVITY


def calculate_airtime(payload_length: int, config: MeshCoreConfig = None) -> float:
    """
    计算 LoRa 数据包的空中时间 (ms)
    基于 LoRa 调制公式
    
    对应 Radio::getEstAirtimeFor()
    
    Args:
        payload_length: 负载长度 (bytes)
        config: 配置对象
    
    Returns:
        空中时间 (ms)
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    sf = config.SPREADING_FACTOR
    bw = config.BANDWIDTH
    cr = config.CODING_RATE
    
    # 符号时间 (ms)
    t_sym = (2 ** sf) / bw * 1000
    
    # 前导码时间
    n_preamble = 8  # 标准 LoRa 前导码长度
    t_preamble = (n_preamble + 4.25) * t_sym
    
    # 是否启用低数据率优化
    low_dr_optimize = 1 if sf >= 11 else 0
    
    # 是否启用隐式头
    implicit_header = 0  # MeshCore 使用显式头
    
    # 有效载荷符号数
    numerator = 8 * payload_length - 4 * sf + 28 + 16 - 20 * implicit_header
    denominator = 4 * (sf - 2 * low_dr_optimize)
    
    if denominator <= 0:
        denominator = 1
    
    payload_symbols = 8 + max(math.ceil(numerator / denominator) * cr, 0)
    
    # 有效载荷时间
    t_payload = payload_symbols * t_sym
    
    return t_preamble + t_payload


def check_collision(packet1_start: float, packet1_duration: float,
                    packet2_start: float, packet2_duration: float) -> bool:
    """
    检查两个数据包是否在时间上重叠（碰撞）
    
    Args:
        packet1_start: 数据包1开始时间
        packet1_duration: 数据包1持续时间
        packet2_start: 数据包2开始时间
        packet2_duration: 数据包2持续时间
    
    Returns:
        是否碰撞
    """
    packet1_end = packet1_start + packet1_duration
    packet2_end = packet2_start + packet2_duration
    
    # 检查时间重叠
    return not (packet1_end <= packet2_start or packet2_end <= packet1_start)


def power_collision(rssi1: float, rssi2: float, config: MeshCoreConfig = None) -> Tuple[bool, bool]:
    """
    检查两个同时到达的数据包的功率碰撞
    考虑捕获效应：如果一个信号比另一个强 CAPTURE_THRESHOLD dB 以上，
    强信号可以"捕获"接收机
    
    Args:
        rssi1: 数据包1的 RSSI
        rssi2: 数据包2的 RSSI
        config: 配置对象
    
    Returns:
        (packet1_collided, packet2_collided)
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    power_diff = abs(rssi1 - rssi2)
    
    if power_diff < config.CAPTURE_THRESHOLD:
        # 双方都碰撞
        return (True, True)
    elif rssi1 > rssi2:
        # 数据包1更强，数据包2被压制
        return (False, True)
    else:
        # 数据包2更强，数据包1被压制
        return (True, False)


def calculate_distance(x1: float, y1: float, x2: float, y2: float) -> float:
    """
    计算两点之间的欧几里得距离
    
    Args:
        x1, y1: 点1坐标
        x2, y2: 点2坐标
    
    Returns:
        距离 (m)
    """
    return math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)


def packet_score(snr: float, packet_len: int, config: MeshCoreConfig = None) -> float:
    """
    计算数据包的质量分数
    对应 Radio::packetScore()
    
    Args:
        snr: 信噪比 (dB)
        packet_len: 数据包长度
        config: 配置对象
    
    Returns:
        质量分数 (0-1之间，越高越好)
    """
    # 简化的评分模型
    # SNR 越高，分数越高
    # 较长的包需要更好的 SNR
    base_score = (snr + 20) / 40  # 归一化到大约 0-1 范围
    length_penalty = packet_len / 255 * 0.1
    
    score = max(0, min(1, base_score - length_penalty))
    return score


def calc_rx_delay(score: float, air_time: float, config: MeshCoreConfig = None) -> int:
    """
    根据数据包质量分数计算接收延迟
    对应 Dispatcher::calcRxDelay()
    
    Args:
        score: 数据包质量分数
        air_time: 空中时间 (ms)
        config: 配置对象
    
    Returns:
        接收延迟 (ms)
    """
    # 公式来自 Dispatcher.cpp:31-33
    # return (int) ((pow(10, 0.85f - score) - 1.0) * air_time);
    delay = int((math.pow(10, 0.85 - score) - 1.0) * air_time)
    
    if config is not None:
        if delay > config.MAX_RX_DELAY:
            delay = config.MAX_RX_DELAY
    
    return max(0, delay)
