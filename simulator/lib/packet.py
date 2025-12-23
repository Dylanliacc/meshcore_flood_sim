"""
MeshCore 数据包结构模块
对应 MeshCore/src/Packet.h 和 Packet.cpp
"""
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Dict, Optional, Set
import hashlib


class RouteType(IntEnum):
    """路由类型，对应 ROUTE_TYPE_* 常量"""
    TRANSPORT_FLOOD = 0x00    # 洪泛模式 + 传输码
    FLOOD = 0x01              # 纯洪泛模式
    DIRECT = 0x02             # 直接路由
    TRANSPORT_DIRECT = 0x03   # 直接路由 + 传输码


class PayloadType(IntEnum):
    """负载类型，对应 PAYLOAD_TYPE_* 常量"""
    REQ = 0x00
    RESPONSE = 0x01
    TXT_MSG = 0x02
    ACK = 0x03
    ADVERT = 0x04
    GRP_TXT = 0x05
    GRP_DATA = 0x06
    ANON_REQ = 0x07
    PATH = 0x08
    TRACE = 0x09
    MULTIPART = 0x0A
    CONTROL = 0x0B
    RAW_CUSTOM = 0x0F


# Header 位掩码 (对应 Packet.h)
PH_ROUTE_MASK = 0x03
PH_TYPE_SHIFT = 2
PH_TYPE_MASK = 0x0F
PH_VER_SHIFT = 6
PH_VER_MASK = 0x03


@dataclass
class MeshCorePacket:
    """
    MeshCore 数据包结构
    对应 MeshCore/src/Packet.h 中的 mesh::Packet 类
    """
    # 包头 (包含 route_type + payload_type + version)
    header: int = 0
    
    # 负载
    payload: bytes = b''
    payload_len: int = 0
    
    # 路径
    path: bytes = b''
    path_len: int = 0
    
    # 传输码
    transport_codes: tuple = (0, 0)
    
    # ===== 发送者信息 =====
    orig_tx_node_id: int = 0       # 原始发送节点
    tx_node_id: int = 0            # 当前发送节点（可能是中继）
    hop_limit: int = 3             # 剩余跳数
    seq: int = 0                   # 序列号
    
    # ===== 物理层属性 =====
    tx_power: float = 22.0         # 发射功率 (dBm)
    time_on_air: float = 0.0       # 空中时间 (ms)
    start_time: float = 0.0        # 发送开始时间 (ms)
    snr: float = 0.0               # 信噪比
    
    # ===== 每节点状态 =====
    # 使用字典，key=node_id，value=状态值
    rssi_at_node: Dict[int, float] = field(default_factory=dict)
    collided_at_node: Dict[int, bool] = field(default_factory=dict)
    received_at_node: Dict[int, bool] = field(default_factory=dict)
    sensed_by_node: Dict[int, bool] = field(default_factory=dict)
    
    # 标记
    _do_not_retransmit: bool = False
    
    @property
    def route_type(self) -> RouteType:
        """获取路由类型"""
        return RouteType(self.header & PH_ROUTE_MASK)
    
    @route_type.setter
    def route_type(self, value: RouteType):
        """设置路由类型"""
        self.header = (self.header & ~PH_ROUTE_MASK) | (value & PH_ROUTE_MASK)
    
    @property
    def payload_type(self) -> PayloadType:
        """获取负载类型"""
        return PayloadType((self.header >> PH_TYPE_SHIFT) & PH_TYPE_MASK)
    
    @payload_type.setter
    def payload_type(self, value: PayloadType):
        """设置负载类型"""
        self.header = (self.header & ~(PH_TYPE_MASK << PH_TYPE_SHIFT)) | ((value & PH_TYPE_MASK) << PH_TYPE_SHIFT)
    
    @property
    def payload_ver(self) -> int:
        """获取负载版本"""
        return (self.header >> PH_VER_SHIFT) & PH_VER_MASK
    
    @property
    def is_flood(self) -> bool:
        """是否为洪泛模式"""
        return self.route_type in (RouteType.FLOOD, RouteType.TRANSPORT_FLOOD)
    
    @property
    def is_direct(self) -> bool:
        """是否为直接路由模式"""
        return self.route_type in (RouteType.DIRECT, RouteType.TRANSPORT_DIRECT)
    
    @property
    def has_transport_codes(self) -> bool:
        """是否有传输码"""
        return self.route_type in (RouteType.TRANSPORT_FLOOD, RouteType.TRANSPORT_DIRECT)
    
    def mark_do_not_retransmit(self):
        """标记不要重传"""
        self._do_not_retransmit = True
        self.header = 0xFF
    
    def is_marked_do_not_retransmit(self) -> bool:
        """是否标记为不重传"""
        return self._do_not_retransmit or self.header == 0xFF
    
    def calculate_hash(self) -> bytes:
        """
        计算数据包哈希，用于去重
        对应 Packet::calculatePacketHash()
        """
        data = bytes([self.header]) + self.payload[:self.payload_len]
        return hashlib.sha256(data).digest()[:8]  # MAX_HASH_SIZE = 8
    
    def get_raw_length(self) -> int:
        """获取编码后的长度"""
        length = 1  # header
        if self.has_transport_codes:
            length += 4  # 2 x uint16
        length += 1  # path_len
        length += self.path_len
        length += self.payload_len
        return length
    
    def copy(self) -> 'MeshCorePacket':
        """创建数据包副本"""
        pkt = MeshCorePacket(
            header=self.header,
            payload=self.payload,
            payload_len=self.payload_len,
            path=self.path,
            path_len=self.path_len,
            transport_codes=self.transport_codes,
            orig_tx_node_id=self.orig_tx_node_id,
            tx_node_id=self.tx_node_id,
            hop_limit=self.hop_limit,
            seq=self.seq,
            tx_power=self.tx_power,
            time_on_air=self.time_on_air,
        )
        return pkt


class MeshMessage:
    """
    用户层消息，代表一条完整的信息
    一个 Message 可能对应多个 Packet（原始发送 + 转发）
    """
    def __init__(self, orig_node_id: int, dest_id: int, gen_time: float, seq: int, 
                 payload: bytes = b'', msg_type: PayloadType = PayloadType.TXT_MSG):
        self.orig_node_id = orig_node_id   # 原始发送者
        self.dest_id = dest_id             # 目标节点 (-1 = 广播)
        self.gen_time = gen_time           # 生成时间
        self.seq = seq                     # 序列号
        self.payload = payload             # 消息内容
        self.msg_type = msg_type           # 消息类型
        
        # 跟踪接收状态
        self.received_by: Set[int] = set()
        self.delivered = False
        self.delivery_time: Optional[float] = None
        self.hops_taken: int = 0


# ===== 常量定义 (对应 MeshCore.h) =====
PUB_KEY_SIZE = 32
SIGNATURE_SIZE = 64
MAX_ADVERT_DATA_SIZE = 32
PATH_HASH_SIZE = 1


@dataclass
class AdvertData:
    """
    广告包数据结构
    对应 Mesh::createAdvert() 创建的 ADVERT 包
    
    原始包格式 (Mesh.cpp:386-419):
        - pub_key: 32字节公钥
        - timestamp: 4字节时间戳
        - signature: 64字节签名
        - app_data: 0-32字节应用数据
    """
    pub_key: bytes = field(default_factory=lambda: bytes(PUB_KEY_SIZE))
    timestamp: int = 0
    signature: bytes = field(default_factory=lambda: bytes(SIGNATURE_SIZE))
    app_data: bytes = b''
    
    def to_payload(self) -> bytes:
        """序列化为负载字节"""
        import struct
        payload = bytearray()
        payload.extend(self.pub_key[:PUB_KEY_SIZE])
        payload.extend(struct.pack('<I', self.timestamp))
        payload.extend(self.signature[:SIGNATURE_SIZE])
        if self.app_data:
            payload.extend(self.app_data[:MAX_ADVERT_DATA_SIZE])
        return bytes(payload)
    
    @classmethod
    def from_payload(cls, payload: bytes) -> Optional['AdvertData']:
        """从负载字节解析"""
        import struct
        if len(payload) < PUB_KEY_SIZE + 4 + SIGNATURE_SIZE:
            return None
        
        i = 0
        pub_key = payload[i:i + PUB_KEY_SIZE]; i += PUB_KEY_SIZE
        timestamp = struct.unpack('<I', payload[i:i + 4])[0]; i += 4
        signature = payload[i:i + SIGNATURE_SIZE]; i += SIGNATURE_SIZE
        app_data = payload[i:i + MAX_ADVERT_DATA_SIZE] if i < len(payload) else b''
        
        return cls(pub_key=pub_key, timestamp=timestamp, signature=signature, app_data=app_data)


@dataclass
class TraceData:
    """
    路径追踪包数据结构
    对应 Mesh::createTrace() 创建的 TRACE 包
    
    原始包格式 (Mesh.cpp:584-598):
        - tag: 4字节标识
        - auth_code: 4字节认证码
        - flags: 1字节标志
        - path (在转发时追加 SNR 到 packet.path)
    
    TRACE 包的特殊之处:
        - 以 DIRECT 路由发送
        - path 存储在 payload 末尾
        - 每一跳会追加 (SNR*4) 到 packet.path
    """
    tag: int = 0
    auth_code: int = 0
    flags: int = 0
    # 目标路径 (要追踪的节点哈希列表)
    target_path: bytes = b''
    # 收集的 SNR 列表 (每一跳的 SNR*4)
    snr_path: bytes = b''
    
    def to_payload(self) -> bytes:
        """
        序列化为负载字节
        注意: 目标路径 (target_path) 附加在负载末尾
        """
        import struct
        payload = bytearray()
        payload.extend(struct.pack('<I', self.tag))
        payload.extend(struct.pack('<I', self.auth_code))
        payload.append(self.flags & 0xFF)
        # 目标路径附加在末尾
        payload.extend(self.target_path)
        return bytes(payload)
    
    @classmethod
    def from_payload(cls, payload: bytes, path_len: int = 0) -> Optional['TraceData']:
        """
        从负载字节解析
        
        Args:
            payload: 负载字节
            path_len: 已走过的路径长度 (用于确定目标路径起始位置)
        """
        import struct
        if len(payload) < 9:  # 4 + 4 + 1
            return None
        
        i = 0
        tag = struct.unpack('<I', payload[i:i + 4])[0]; i += 4
        auth_code = struct.unpack('<I', payload[i:i + 4])[0]; i += 4
        flags = payload[i]; i += 1
        target_path = payload[i:] if i < len(payload) else b''
        
        return cls(tag=tag, auth_code=auth_code, flags=flags, target_path=target_path)
    
    def get_next_hop_hash(self, current_path_len: int) -> Optional[bytes]:
        """
        获取下一跳的哈希
        
        Args:
            current_path_len: 当前已走过路径的长度
        
        Returns:
            下一跳哈希，如果已到达终点返回 None
        """
        if current_path_len >= len(self.target_path):
            return None
        return self.target_path[current_path_len:current_path_len + PATH_HASH_SIZE]


def create_advert_packet(identity, timestamp: int, app_data: bytes = b'', 
                         hop_limit: int = 3, tx_power: float = 22.0) -> MeshCorePacket:
    """
    创建广告数据包
    对应 Mesh::createAdvert()
    
    Args:
        identity: 发送者的 LocalIdentity
        timestamp: 当前时间戳
        app_data: 应用数据 (最大 32 字节)
        hop_limit: 跳数限制
        tx_power: 发射功率
    
    Returns:
        ADVERT 类型数据包
    """
    # 截断应用数据
    if len(app_data) > MAX_ADVERT_DATA_SIZE:
        app_data = app_data[:MAX_ADVERT_DATA_SIZE]
    
    # 创建签名 (模拟)
    message = identity.pub_key + timestamp.to_bytes(4, 'little') + app_data
    signature = identity.sign(message) if hasattr(identity, 'sign') else bytes(SIGNATURE_SIZE)
    
    # 创建广告数据
    advert = AdvertData(
        pub_key=identity.pub_key,
        timestamp=timestamp,
        signature=signature,
        app_data=app_data
    )
    
    # 创建数据包
    packet = MeshCorePacket(
        payload=advert.to_payload(),
        payload_len=len(advert.to_payload()),
        hop_limit=hop_limit,
        tx_power=tx_power,
    )
    packet.payload_type = PayloadType.ADVERT
    # ADVERT 以洪泛模式发送
    packet.route_type = RouteType.FLOOD
    
    return packet


def create_trace_packet(tag: int, auth_code: int, target_path: bytes,
                        flags: int = 0, hop_limit: int = 3, 
                        tx_power: float = 22.0) -> MeshCorePacket:
    """
    创建路径追踪数据包
    对应 Mesh::createTrace()
    
    TRACE 包用于追踪特定路径并收集每一跳的 SNR
    
    Args:
        tag: 追踪标识 (用于匹配响应)
        auth_code: 认证码
        target_path: 要追踪的路径 (节点哈希列表)
        flags: 标志位
        hop_limit: 跳数限制
        tx_power: 发射功率
    
    Returns:
        TRACE 类型数据包
    """
    trace = TraceData(
        tag=tag,
        auth_code=auth_code,
        flags=flags,
        target_path=target_path
    )
    
    # 创建数据包
    packet = MeshCorePacket(
        payload=trace.to_payload(),
        payload_len=len(trace.to_payload()),
        hop_limit=hop_limit,
        tx_power=tx_power,
    )
    packet.payload_type = PayloadType.TRACE
    # TRACE 以直接路由模式发送
    packet.route_type = RouteType.DIRECT
    # path_len 初始为 0 (用于存储收集的 SNR)
    packet.path_len = 0
    packet.path = b''
    
    return packet

