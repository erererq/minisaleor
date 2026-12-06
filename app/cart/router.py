# 🟥 [HAND-WRITE] 本文件定义购物车 5 个接口（查整车、加购、改数量、删单条、清空），
# 全部挂 Depends(get_current_user) 上锁，路由层只收请求并翻译 service 抛出的业务异常。

# 【框架语法糖】引入 Annotated 配合 Depends/Path 声明参数依赖与路径校验。
from typing import Annotated

# 引入路由容器、依赖、HTTP 异常、Path 路径校验与状态码常量；删了无法定义接口。
from fastapi import APIRouter, Depends, HTTPException, Path, status

# 【可选规范】引入 Session 类型注解，获得数据库会话补全提示。
from sqlalchemy.orm import Session

# 跨文件引入购物车入参/出参 Schema 与业务服务函数、自定义业务异常。
from app.cart.schemas import CartItemAdd, CartItemRead, CartItemUpdate, CartRead
from app.cart.service import (
    CartItemNotExistError,
    CartLimitExceededError,
    StockNotEnoughError,
    VariantNotFoundError,
    cart_add,
    cart_clear,
    cart_item_delete,
    cart_item_update,
    get_cart,
)

# 跨文件引入请求级数据库依赖、登录鉴权依赖与 User 模型。
from app.core.database import get_db
from app.users.deps import get_current_user
from app.users.models import User

# 【通用规则】购物车子路由器；谁挂载它：app/main.py 通过 app.include_router(cart_router)。
cart_router = APIRouter(prefix="/api/v1/cart", tags=["cart_items"])


# 接口 1：查看当前登录用户的购物车汇总（GET /api/v1/cart，空车返回空列表和 0.00）。
@cart_router.get(
    "",
    response_model=CartRead,
    summary="查看购物车",
)
def read_cart(
    db: Annotated[Session, Depends(get_db)],
    # 【通用规则】user_id 永远只从 JWT 鉴权依赖里拿，绝不让前端通过请求体或 URL 传 user_id！
    current_user: Annotated[User, Depends(get_current_user)],
) -> CartRead:
    return get_cart(db, user_id=current_user.id)


# @cart_router.get(
#     "/items/{item_id}",
#     response_model=CartItemRead,
#     summary="查询商品单条",
# )
# def read_cart_item(
#     db:Annotated[Session,Depends(get_db)],
#     current_user:Annotated[User,Depends(get_current_user)],
#     item_id:int,
#     )->CartItemRead:
#     get_cart_item_by_id(db,user_id=current_user.id,item_id=item_id)


# 接口 2（扩展接口）：直接把某条购物车记录的数量改成新值（PATCH /api/v1/cart/items/{item_id}）。
@cart_router.patch(
    "/items/{item_id}",
    response_model=CartItemRead,
    summary="修改购物车商品数量",
)
def update_item_count(
    db: Annotated[Session, Depends(get_db)],
    # Path(ge=1) 在门口挡掉负数或 0 的路径 ID（如 /items/0 直接 422）。
    item_id: Annotated[int, Path(ge=1)],
    current_user: Annotated[User, Depends(get_current_user)],
    payload: CartItemUpdate,
) -> CartItemRead:
    # 接住业务层抛出的 3 种异常，分别翻译成 404（不存在/未上架）与 400（库存不足）。
    try:
        return cart_item_update(
            db, item_id=item_id, payload=payload, user_id=current_user.id
        )
    except CartItemNotExistError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(e)
        ) from e
    except VariantNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(e)
        ) from e
    except StockNotEnoughError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
        ) from e


# 接口 3：向购物车加入商品或累加已有 SKU 数量（POST /api/v1/cart/items）。
@cart_router.post(
    "/items",
    response_model=CartItemRead,
    summary="向购物车增加商品",
    status_code=status.HTTP_201_CREATED,
)
def add_cart_item(
    db: Annotated[Session, Depends(get_db)],
    payload: CartItemAdd,
    current_user: Annotated[User, Depends(get_current_user)],
) -> CartItemRead:
    # 路由层不碰 SQL，只把业务异常翻译成对应的 HTTP 404 / 400 状态码。
    try:
        return cart_add(db, current_user.id, payload)
    except VariantNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e
    except StockNotEnoughError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except CartLimitExceededError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


# 接口 4：删除购物车里的某一条记录（DELETE /api/v1/cart/items/{item_id}，成功返回 204 无内容）。
@cart_router.delete(
    "/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除购物车商品",
)
def delete_cart_item(
    db: Annotated[Session, Depends(get_db)],
    item_id: Annotated[int, Path(ge=1)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    try:
        cart_item_delete(db, user_id=current_user.id, item_id=item_id)
    # 如果记录不存在或属于其他用户，统一回 404 不泄露别人的信息。
    except CartItemNotExistError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


# 接口 5（扩展接口）：一键清空当前用户的全部购物车记录（DELETE /api/v1/cart/items）。
@cart_router.delete(
    "/items",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="清空购物车",
)
def clear_user_cart(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    cart_clear(db, user_id=current_user.id)


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# cart_router: APIRouter('/api/v1/cart', 5 个接口) -> 购物车模块路由列表
# current_user: User(id=2, email='user@example.com') -> 从 JWT 验签拿到的当前买家
# item_id: 1（Path(ge=1) 校验后的正整数） -> 要改/删的 cart_items 行主键
