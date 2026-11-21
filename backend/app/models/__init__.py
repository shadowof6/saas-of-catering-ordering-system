"""集中导入所有模型，供 Alembic autogenerate 与 create_all 发现。"""
from app.db.base import Base  # noqa: F401
from app.models.activity import (  # noqa: F401
    CheckInRecord,  # noqa: F401
    Coupon,  # noqa: F401
    CouponTemplate,  # noqa: F401
    CouponType,  # noqa: F401
    StoreActivity,  # noqa: F401
)
from app.models.activity_group import ActivityGroup  # noqa: F401
from app.models.leaderboard import LeaderboardSnapshot  # noqa: F401
from app.models.member import Member  # noqa: F401
from app.models.member_ext import (
    InitialPoints,  # noqa: F401
    MemberLevel,  # noqa: F401
    PointsFlow,  # noqa: F401
    RechargeOrder,  # noqa: F401
    RechargePackage,  # noqa: F401
)
from app.models.new_user import MemberNewUserPurchase  # noqa: F401
from app.models.operation_log import OperationLog  # noqa: F401
from app.models.order import Order, OrderItem  # noqa: F401
from app.models.print_job import PrintJob  # noqa: F401
from app.models.seat import Seat  # noqa: F401
from app.models.shop import Category, Product  # noqa: F401
from app.models.tenant import StoreConfig, Tenant  # noqa: F401
from app.models.user import MerchantUser, PlatformAdmin  # noqa: F401
