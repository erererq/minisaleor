from datetime import UTC, datetime
from sqlalchemy import Boolean,String,DateTime
from sqlalchemy.orm import Mapped,mapped_column
from app.core.database import Base

class User(Base):
    """用户数据库表模型（ORM Model）。
    
        对照：
        - full-stack-fastapi-template 在 app/models.py 中把所有表放一起；
        - fastapi-best-practices 推荐按业务域拆分目录，所以这里放在 app/users/models.py；
        - 后续 Stage 2 会新增 app/products/models.py，Stage 3 会新增购物车和订单模型。
        """
    __tablename__ = "users"

    id:Mapped[int]=mapped_column(primary_key=True,autoincrement=True)
    email:Mapped[str]=mapped_column(String(255),unique=True,index=True,nullable=False)
    hashed_password:Mapped[str]=mapped_column(String(100),nullable=False)
    full_name:Mapped[str]=mapped_column(String(255),nullable=False)
    is_active:Mapped[bool]=mapped_column(Boolean,default=True,nullable=False)
    is_admin:Mapped[bool]=mapped_column(Boolean,default=False,nullable=False)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(UTC),nullable=False)
