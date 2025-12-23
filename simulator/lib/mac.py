"""
MeshCore MAC 层模拟模块
实现退避策略和信道接入控制
对应 Mesh.cpp 和 Dispatcher.cpp 中的 MAC 相关逻辑
"""
import random
from typing import Optional
from .config import MeshCoreConfig
from .phy import calculate_airtime


class RandomNumberGenerator:
    """
    随机数生成器，对应 MeshCore 的 RNG 接口
    """
    def __init__(self, seed: Optional[int] = None):
        self.rng = random.Random(seed)
    
    def next_int(self, min_val: int, max_val: int) -> int:
        """生成 [min_val, max_val] 范围内的随机整数"""
        return self.rng.randint(min_val, max_val)
    
    def random_bytes(self, length: int) -> bytes:
        """生成随机字节"""
        return bytes(self.rng.randint(0, 255) for _ in range(length))
    
    def random_float(self, min_val: float = 0.0, max_val: float = 1.0) -> float:
        """生成随机浮点数"""
        return self.rng.uniform(min_val, max_val)


def get_retransmit_delay(packet_raw_length: int, rng: RandomNumberGenerator, 
                         config: MeshCoreConfig = None) -> int:
    """
    计算重传延迟 (ms)
    精确复刻 Mesh::getRetransmitDelay() 的逻辑
    
    原始代码 (Mesh.cpp:17-21):
        uint32_t t = (_radio->getEstAirtimeFor(packet->getRawLength()) * 52 / 50) / 2;
        return _rng->nextInt(0, 5)*t;
    
    Args:
        packet_raw_length: 数据包原始长度
        rng: 随机数生成器
        config: 配置对象
    
    Returns:
        重传延迟 (ms)
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    # 计算空中时间
    airtime = calculate_airtime(packet_raw_length, config)
    
    # 复刻原始公式
    t = int((airtime * 52 / 50) / 2)
    
    return rng.next_int(0, 5) * t


def get_direct_retransmit_delay(packet_raw_length: int, rng: RandomNumberGenerator,
                                 config: MeshCoreConfig = None) -> int:
    """
    计算直接路由的重传延迟 (ms)
    对应 Mesh::getDirectRetransmitDelay()
    
    默认返回 0，子类可以覆盖
    
    Args:
        packet_raw_length: 数据包原始长度
        rng: 随机数生成器
        config: 配置对象
    
    Returns:
        重传延迟 (ms)
    """
    return 0  # 默认无延迟


def get_cad_fail_retry_delay(rng: RandomNumberGenerator) -> int:
    """
    计算 CAD 失败重试延迟 (ms)
    精确复刻 Mesh::getCADFailRetryDelay() 的逻辑
    
    原始代码 (Mesh.cpp:29-31):
        return _rng->nextInt(1, 4)*120;
    
    Args:
        rng: 随机数生成器
    
    Returns:
        重试延迟 (ms)
    """
    return rng.next_int(1, 4) * 120


def get_airtime_budget_delay(air_time: float, config: MeshCoreConfig = None) -> float:
    """
    计算空中时间预算延迟
    对应 Dispatcher::getAirtimeBudgetFactor()
    
    发送后需要等待 air_time * AIRTIME_BUDGET_FACTOR 的时间才能再次发送
    
    Args:
        air_time: 发送使用的空中时间 (ms)
        config: 配置对象
    
    Returns:
        需要等待的时间 (ms)
    """
    if config is None:
        from .config import DEFAULT_CONFIG
        config = DEFAULT_CONFIG
    
    return air_time * config.AIRTIME_BUDGET_FACTOR


def calculate_priority(payload_type: int, path_len: int, is_direct: bool) -> int:
    """
    计算发送优先级
    对应 Mesh.cpp 中 sendFlood/sendDirect 的优先级分配逻辑
    
    优先级越低 = 越先发送
    
    Args:
        payload_type: 负载类型
        path_len: 路径长度
        is_direct: 是否为直接路由
    
    Returns:
        优先级值 (0 = 最高)
    """
    from .packet import PayloadType
    
    if is_direct:
        if payload_type == PayloadType.TRACE:
            return 5
        elif payload_type == PayloadType.PATH:
            return 1
        else:
            return 0  # 直接路由流量最高优先级
    else:
        # 洪泛模式
        if payload_type == PayloadType.PATH:
            return 2
        elif payload_type == PayloadType.ADVERT:
            return 3
        else:
            # 对于洪泛转发，越远的节点优先级越低
            return max(1, path_len)


class ChannelState:
    """
    信道状态管理
    实现 Listen-Before-Talk (LBT) 逻辑
    """
    def __init__(self, config: MeshCoreConfig = None):
        if config is None:
            from .config import DEFAULT_CONFIG
            config = DEFAULT_CONFIG
        
        self.config = config
        self.busy_until: float = 0.0  # 信道忙到什么时候
        self.cad_busy_start: float = 0.0
    
    def is_busy(self, current_time: float) -> bool:
        """检查信道是否忙"""
        return current_time < self.busy_until
    
    def mark_busy(self, current_time: float, duration: float):
        """标记信道忙"""
        end_time = current_time + duration
        if end_time > self.busy_until:
            self.busy_until = end_time
    
    def check_cad_timeout(self, current_time: float) -> bool:
        """
        检查 CAD 是否超时
        对应 Dispatcher.cpp:234-239

        Args:
            current_time: 当前时间

        Returns:
            是否超时
        """
        if self.cad_busy_start == 0:
            return False
        
        return (current_time - self.cad_busy_start) > self.config.CAD_FAIL_MAX_DURATION
