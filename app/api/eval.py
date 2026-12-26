from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password
from app.models.user import User, RiderProfile, RestaurantProfile
from app.schemas.eval import ActorCreate


router = APIRouter(
    prefix="/api/eval",
    tags=["Evaluation"],
)

settings = get_settings()


@router.post(
    "/actors",
    status_code=status.HTTP_201_CREATED,
)
async def create_evaluation_actor(
    data: ActorCreate,
    db: AsyncSession = Depends(get_db),
):
    # Evaluation endpoints must be explicitly enabled.
    if not settings.ENABLE_EVAL_ENDPOINTS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation endpoints are disabled",
        )

    # Check for an existing email.
    result = await db.execute(
        select(User).where(User.email == data.email)
    )

    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    # Create the main user record.
    user = User(
        name=data.name,
        email=data.email,
        password_hash=hash_password(data.password),
        role=data.role,
    )

    db.add(user)

    try:
        # Flush generates the user ID without committing yet.
        await db.flush()

        # Create the appropriate role-specific profile.
        if data.role == "rider":
            rider_profile = RiderProfile(
                user_id=user.id,
                capacity=data.capacity,
                vehicle=data.vehicle,
            )
            db.add(rider_profile)

        elif data.role == "restaurant":
            restaurant_profile = RestaurantProfile(
                user_id=user.id,
                lat=data.latitude,
                lng=data.longitude,
                address=data.address,
            )
            db.add(restaurant_profile)

        # Save user and profile together.
        await db.commit()
        await db.refresh(user)

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not create actor because of a database conflict",
        )

    return {
        "message": "Evaluation actor created successfully",
        "actor": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
        },
    }