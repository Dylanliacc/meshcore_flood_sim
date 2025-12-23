"""
MeshCore 路由策略模块
实现泛洪算法优化和自适应路由策略

主要优化:
1. 概率转发 (Probabilistic Forwarding) - 减少广播风暴
2. 拥塞感知 (Congestion-Aware) - 根据信道利用率调整转发
3. SNR加权 (SNR-Weighted) - 信号质量好的节点优先转发
4. 距离感知 (Distance-Aware) - 避免近距离重复覆盖
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional, Tuple
import random

from .packet import RouteType, MeshCorePacket


class FloodOptimization(Enum):
    """泛洪优化策略类型"""
    NONE = "none"                      # 无优化，标准泛洪
    PROBABILISTIC = "probabilistic"    # 概率转发
    CONGESTION_AWARE = "congestion"    # 拥塞感知
    SNR_WEIGHTED = "snr_weighted"      # SNR加权
    GOSSIP = "gossip"                  # Gossip协议
    SMART = "smart"                    # 智能组合策略


@dataclass
class RoutingMetrics:
    """路由决策所需的网络指标"""
    channel_utilization: float = 0.0   # 信道利用率 (0-1)
    snr: float = 0.0                   # 信噪比 (dB)
    path_len: int = 0                  # 当前路径长度
    hop_limit: int = 3                 # 剩余跳数
    collision_rate: float = 0.0        # 碰撞率
    neighbor_count: int = 0            # 邻居数量


@dataclass
class FloodOptConfig:
    """泛洪优化配置参数"""
    # 概率转发参数
    base_forward_prob: float = 0.8     # 基础转发概率
    min_forward_prob: float = 0.3      # 最小转发概率
    
    # 拥塞感知参数
    congestion_threshold: float = 0.5  # 拥塞阈值 (信道利用率)
    congestion_decay: float = 0.5      # 拥塞惩罚系数
    
    # SNR 参数
    snr_threshold: float = -5.0        # SNR 阈值 (dB)
    snr_scale: float = 20.0            # SNR 归一化系数
    
    # 路径长度参数
    path_penalty_factor: float = 0.1   # 每跳惩罚因子
    max_path_penalty: float = 0.5      # 最大路径惩罚
    
    # Gossip 参数
    gossip_prob: float = 0.65          # Gossip 基础概率
    gossip_fanout: int = 3             # Gossip 扇出数
    
    # 智能策略权重
    weight_congestion: float = 0.35    # 拥塞权重
    weight_snr: float = 0.35           # SNR权重
    weight_path: float = 0.30          # 路径长度权重


class FloodOptimizer:
    """
    泛洪算法优化器
    
    实现多种泛洪优化策略，可单独使用或组合使用：
    
    1. 概率转发: 以固定概率决定是否转发，减少冗余传输
    2. 拥塞感知: 信道忙时降低转发概率，缓解网络拥塞
    3. SNR加权: 信号质量好的节点更可能转发（类似MPR选择）
    4. Gossip: 经典流言协议，以概率p传播
    5. 智能组合: 综合考虑多个因素的加权决策
    """
    
    def __init__(self, optimization: FloodOptimization = FloodOptimization.SMART,
                 config: FloodOptConfig = None, seed: int = None):
        """
        初始化优化器
        
        Args:
            optimization: 优化策略类型
            config: 优化配置
            seed: 随机种子
        """
        self.optimization = optimization
        self.config = config or FloodOptConfig()
        self.rng = random.Random(seed)
        
        # 策略函数映射
        self._strategy_funcs = {
            FloodOptimization.NONE: self._no_optimization,
            FloodOptimization.PROBABILISTIC: self._probabilistic_forward,
            FloodOptimization.CONGESTION_AWARE: self._congestion_aware_forward,
            FloodOptimization.SNR_WEIGHTED: self._snr_weighted_forward,
            FloodOptimization.GOSSIP: self._gossip_forward,
            FloodOptimization.SMART: self._smart_forward,
        }
    
    def should_forward(self, metrics: RoutingMetrics) -> Tuple[bool, float]:
        """
        决定是否应该转发泛洪数据包
        
        Args:
            metrics: 网络指标
        
        Returns:
            (是否转发, 计算的转发概率)
        """
        strategy_func = self._strategy_funcs.get(
            self.optimization, self._no_optimization
        )
        prob = strategy_func(metrics)
        should_fwd = self.rng.random() < prob
        return should_fwd, prob
    
    def calculate_forward_delay(self, metrics: RoutingMetrics, 
                                 base_delay: float) -> float:
        """
        计算转发延迟
        
        使用SNR加权延迟: SNR越高，延迟越短，优先转发
        这样信号质量好的节点可以先覆盖区域，抑制其他节点的重复转发
        
        Args:
            metrics: 网络指标
            base_delay: 基础延迟 (ms)
        
        Returns:
            调整后的延迟 (ms)
        """
        if self.optimization == FloodOptimization.NONE:
            return base_delay
        
        # SNR 归一化到 [0, 1]
        snr_norm = min(1.0, max(0.0, (metrics.snr + 10) / self.config.snr_scale))
        
        # SNR 越高，延迟越短
        # delay_factor in [0.3, 1.0]
        delay_factor = 1.0 - 0.7 * snr_norm
        
        return base_delay * delay_factor
    
    # ===== 优化策略实现 =====
    
    def _no_optimization(self, metrics: RoutingMetrics) -> float:
        """无优化，始终转发"""
        return 1.0
    
    def _probabilistic_forward(self, metrics: RoutingMetrics) -> float:
        """
        概率转发
        
        以固定概率 p 决定是否转发，简单有效地减少冗余
        """
        return self.config.base_forward_prob
    
    def _congestion_aware_forward(self, metrics: RoutingMetrics) -> float:
        """
        拥塞感知转发
        
        公式: P = base * (1 - decay * max(0, util - threshold))
        
        当信道利用率超过阈值时，线性降低转发概率
        """
        base = self.config.base_forward_prob
        util = metrics.channel_utilization
        threshold = self.config.congestion_threshold
        decay = self.config.congestion_decay
        
        if util <= threshold:
            return base
        
        # 超过阈值，按比例降低
        congestion_factor = (util - threshold) / (1 - threshold)
        prob = base * (1 - decay * congestion_factor)
        
        return max(self.config.min_forward_prob, prob)
    
    def _snr_weighted_forward(self, metrics: RoutingMetrics) -> float:
        """
        SNR加权转发
        
        信号质量好的节点更可能转发（类似MPR选择思想）
        SNR越高，转发概率越高
        """
        base = self.config.base_forward_prob
        snr = metrics.snr
        threshold = self.config.snr_threshold
        scale = self.config.snr_scale
        
        # SNR 归一化并映射到概率
        snr_factor = min(1.0, max(0.3, (snr - threshold) / scale + 0.5))
        
        return base * snr_factor
    
    def _gossip_forward(self, metrics: RoutingMetrics) -> float:
        """
        Gossip协议
        
        经典的流言传播算法，以固定概率传播
        理论上可以用 O(n log n) 的消息数达到全网传播
        """
        return self.config.gossip_prob
    
    def _smart_forward(self, metrics: RoutingMetrics) -> float:
        """
        智能组合策略
        
        综合考虑多个因素:
        1. 信道利用率 - 拥塞时降低
        2. SNR - 信号好时提高
        3. 路径长度 - 路径长时降低
        
        公式: P = base * (w1*f1 + w2*f2 + w3*f3) / (w1+w2+w3)
        """
        cfg = self.config
        
        # 1. 拥塞因子 (0-1，越低越拥塞)
        util = metrics.channel_utilization
        if util <= cfg.congestion_threshold:
            congestion_factor = 1.0
        else:
            excess = (util - cfg.congestion_threshold) / (1 - cfg.congestion_threshold)
            congestion_factor = 1.0 - cfg.congestion_decay * excess
        congestion_factor = max(0.2, congestion_factor)
        
        # 2. SNR因子 (0-1，越高信号越好)
        snr_norm = min(1.0, max(0.0, (metrics.snr + 10) / cfg.snr_scale))
        snr_factor = 0.3 + 0.7 * snr_norm
        
        # 3. 路径因子 (0-1，越长越低)
        path_penalty = min(cfg.max_path_penalty, cfg.path_penalty_factor * metrics.path_len)
        path_factor = 1.0 - path_penalty
        
        # 4. 密度因子 (新): 邻居越多，转发概率越低
        # 假设 8 个邻居为高密度参考点
        density_factor = 1.0
        if metrics.neighbor_count > 4:
            density_penalty = min(0.6, (metrics.neighbor_count - 4) * 0.1)
            density_factor = 1.0 - density_penalty
        
        # 加权组合 (重新归一化权重)
        w1, w2, w3, w4 = cfg.weight_congestion, cfg.weight_snr, cfg.weight_path, 0.4
        total_weight = w1 + w2 + w3 + w4
        
        combined = (w1 * congestion_factor + w2 * snr_factor + w3 * path_factor + w4 * density_factor) / total_weight
        
        prob = cfg.base_forward_prob * combined
        
        return max(cfg.min_forward_prob, min(1.0, prob))


# ===== 工厂函数 =====

def create_flood_optimizer(strategy: str = "smart", 
                           config: FloodOptConfig = None,
                           seed: int = None) -> FloodOptimizer:
    """
    创建泛洪优化器
    
    Args:
        strategy: 策略名称 ('none', 'probabilistic', 'congestion', 
                  'snr_weighted', 'gossip', 'smart')
        config: 配置参数
        seed: 随机种子
    
    Returns:
        FloodOptimizer 实例
    """
    strategy_map = {
        'none': FloodOptimization.NONE,
        'probabilistic': FloodOptimization.PROBABILISTIC,
        'prob': FloodOptimization.PROBABILISTIC,
        'congestion': FloodOptimization.CONGESTION_AWARE,
        'congestion_aware': FloodOptimization.CONGESTION_AWARE,
        'snr': FloodOptimization.SNR_WEIGHTED,
        'snr_weighted': FloodOptimization.SNR_WEIGHTED,
        'gossip': FloodOptimization.GOSSIP,
        'smart': FloodOptimization.SMART,
        'adaptive': FloodOptimization.SMART,
    }
    
    opt_type = strategy_map.get(strategy.lower(), FloodOptimization.SMART)
    return FloodOptimizer(opt_type, config, seed)


# ===== 统计辅助 =====

@dataclass
class FloodStats:
    """泛洪优化统计"""
    total_forward_decisions: int = 0    # 总转发决策次数
    actual_forwards: int = 0            # 实际转发次数
    suppressed_forwards: int = 0        # 抑制的转发次数
    avg_forward_prob: float = 0.0       # 平均转发概率
    
    def record_decision(self, forwarded: bool, prob: float):
        """记录一次转发决策"""
        self.total_forward_decisions += 1
        if forwarded:
            self.actual_forwards += 1
        else:
            self.suppressed_forwards += 1
        
        # 更新平均概率
        n = self.total_forward_decisions
        self.avg_forward_prob = ((n - 1) * self.avg_forward_prob + prob) / n
    
    @property
    def forward_rate(self) -> float:
        """实际转发率"""
        if self.total_forward_decisions == 0:
            return 0.0
        return self.actual_forwards / self.total_forward_decisions
    
    @property
    def suppression_rate(self) -> float:
        """抑制率"""
        if self.total_forward_decisions == 0:
            return 0.0
        return self.suppressed_forwards / self.total_forward_decisions
