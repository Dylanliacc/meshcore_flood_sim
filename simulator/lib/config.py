"""
MeshCore 模拟器配置模块
对应 MeshCore 原始代码中的常量和配置参数
"""
from dataclasses import dataclass, field
from typing import Optional
import yaml


@dataclass
class MeshCoreConfig:
    """模拟器配置，映射 MeshCore 的协议参数"""
    
    # ===== 场景参数 =====
    AREA_SIZE: int = 10000          # 区域大小 (m)
    NR_NODES: int = 10              # 节点数量
    SEED: Optional[int] = None      # 随机种子 (None = 随机)
    
    # ===== MeshCore 协议参数 (对应 MeshCore.h) =====
    MAX_HASH_SIZE: int = 8
    PUB_KEY_SIZE: int = 32
    PATH_HASH_SIZE: int = 1
    MAX_PACKET_PAYLOAD: int = 184   # 最大负载
    MAX_PATH_SIZE: int = 64         # 最大路径长度
    MAX_TRANS_UNIT: int = 255
    
    # 默认跳数限制
    HOP_LIMIT: int = 3
    
    # ===== LoRa 物理层参数 =====
    FREQUENCY: float = 915e6        # Hz
    BANDWIDTH: float = 125e3        # Hz
    SPREADING_FACTOR: int = 10
    CODING_RATE: int = 5            # 4/5
    TX_POWER: float = 22.0          # dBm
    
    # 接收灵敏度 (dBm) - 根据 SF 不同而变化
    # SF7: -123, SF8: -126, SF9: -129, SF10: -132, SF11: -134.5, SF12: -137
    SENSITIVITY: float = -132.0     # SF10 默认值
    
    # 噪声底 (dBm)
    NOISE_FLOOR: float = -120.0
    
    # 捕获效应阈值 (dB)
    CAPTURE_THRESHOLD: float = 6.0
    
    # ===== 路径损耗模型参数 =====
    # Log-Distance 模型: PL = PL0 + 10 * gamma * log10(d / d0)
    PATH_LOSS_EXPONENT: float = 2.8     # gamma, 城市/郊区环境
    PATH_LOSS_REF_DIST: float = 1.0     # d0, 参考距离 (m)
    PATH_LOSS_REF_LOSS: float = 40.0    # PL0, 参考距离处的损耗 (dB)
    
    # ===== 仿真参数 =====
    SIM_TIME: int = 1800000         # 仿真时长 (ms)
    MESSAGE_PERIOD: int = 100000    # 消息生成间隔 (ms)
    PACKET_LENGTH: int = 40         # 默认负载长度 (bytes)
    
    # ===== MAC 层参数 (对应 Mesh.cpp 中的逻辑) =====
    # 空中时间预算因子 (对应 Dispatcher::getAirtimeBudgetFactor)
    AIRTIME_BUDGET_FACTOR: float = 2.0  # 33.3% 占空比
    
    # CAD 失败最大持续时间 (ms)
    CAD_FAIL_MAX_DURATION: int = 4000
    
    # 接收延迟阈值 (ms)
    RX_DELAY_THRESHOLD: int = 50
    MAX_RX_DELAY: int = 32000
    
    # ===== 泛洪优化参数 =====
    # 优化策略: 'none', 'probabilistic', 'congestion', 'snr_weighted', 'gossip', 'smart'
    FLOOD_OPTIMIZATION: str = 'smart'
    
    # 概率转发参数
    BASE_FORWARD_PROB: float = 0.8      # 基础转发概率
    MIN_FORWARD_PROB: float = 0.3       # 最小转发概率
    
    # 拥塞感知参数
    CONGESTION_THRESHOLD: float = 0.5   # 拥塞阈值 (信道利用率)
    CONGESTION_DECAY: float = 0.5       # 拥塞惩罚系数
    
    # SNR 权重参数
    SNR_THRESHOLD: float = -5.0         # SNR 阈值 (dB)
    SNR_SCALE: float = 20.0             # SNR 归一化系数
    
    # Gossip 参数
    GOSSIP_PROB: float = 0.65           # Gossip 基础概率
    
    # ===== 输出控制 =====
    VERBOSE: bool = True
    PLOT_RESULTS: bool = True
    
    @classmethod
    def from_yaml(cls, path: str) -> 'MeshCoreConfig':
        """从 YAML 文件加载配置"""
        with open(path, 'r') as f:
            data = yaml.safe_load(f)
        return cls(**data)
    
    def to_yaml(self, path: str) -> None:
        """保存配置到 YAML 文件"""
        with open(path, 'w') as f:
            yaml.dump(self.__dict__, f, default_flow_style=False)


# 默认配置实例
DEFAULT_CONFIG = MeshCoreConfig()
