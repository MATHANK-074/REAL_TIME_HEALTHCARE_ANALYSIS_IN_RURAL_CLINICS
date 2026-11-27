from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from typing import List
import datetime
from bson import ObjectId

from ..database import get_db
from ..schemas import Token, UserLogin, UserCreate, User as UserSchema
from ..utils.auth import hash_password, verify_password, create_access_token, decode_access_token
from ..services.audit import log_audit

router = APIRouter(prefix="/auth", tags=["Authentication"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")

def serialize_user(user: dict) -> dict:
    if user and "_id" in user:
        user["id"] = str(user.pop("_id"))
    return user

def get_current_user(token: str = Depends(oauth2_scheme), db = Depends(get_db)):
    """Dependency to retrieve and validate the currently authenticated user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception
        
    email: str = payload.get("sub")
    if email is None:
        raise credentials_exception
        
    user = db.users.find_one({"email": email})
    if user is None:
        raise credentials_exception
        
    if not user.get("is_active"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="User account is deactivated"
        )
        
    return serialize_user(user)

def require_role(roles: List[str]):
    """Role-based authorization check decorator."""
    def role_dependency(current_user: dict = Depends(get_current_user)):
        if current_user.get("role") not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {', '.join(roles)}"
            )
        return current_user
    return role_dependency


@router.post("/register", response_model=UserSchema, status_code=status.HTTP_201_CREATED)
def register(user_data: UserCreate, db = Depends(get_db), current_user: dict = Depends(require_role(["ADMIN"]))):
    """Register a new system user (Nurse, Doctor, Admin). Admin only."""
    # Check if email exists
    existing_user = db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email address already registered"
        )
        
    # Validate optional hierarchy references (supporting ObjectId or legacy string IDs)
    def _validate_ref(collection, doc_id, label):
        if not doc_id:
            return
        doc = None
        if ObjectId.is_valid(str(doc_id)):
            doc = collection.find_one({"_id": ObjectId(str(doc_id))})
        if not doc:
            doc = collection.find_one({"_id": str(doc_id)})
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Selected {label} does not exist"
            )

    _validate_ref(db.districts, user_data.district_id, "district")
    _validate_ref(db.subdistricts, user_data.subdistrict_id, "subdistrict")
    _validate_ref(db.villages, user_data.village_id, "village")
    _validate_ref(db.areas, user_data.area_id, "area")
    _validate_ref(db.clinics, user_data.clinic_id, "clinic")

    hashed_pw = hash_password(user_data.password)
    
    new_user = {
        "name": user_data.name,
        "email": user_data.email,
        "password_hash": hashed_pw,
        "role": user_data.role.upper(),
        "phone": user_data.phone,
        "district_id": user_data.district_id,
        "subdistrict_id": user_data.subdistrict_id,
        "village_id": user_data.village_id,
        "area_id": user_data.area_id,
        "clinic_id": user_data.clinic_id,
        "qualification": user_data.qualification,
        "patient_id": user_data.patient_id,
        "is_active": True,
        "created_at": datetime.datetime.utcnow(),
        "updated_at": datetime.datetime.utcnow()
    }
    
    result = db.users.insert_one(new_user)
    new_user["_id"] = result.inserted_id
    new_user_serialized = serialize_user(new_user)
    
    # Audit log registration
    log_audit(db, new_user_serialized["id"], "REGISTER_USER", "users", new_user_serialized["id"], f"Registered user email={new_user_serialized['email']} role={new_user_serialized['role']}")
    
    return new_user_serialized


@router.post("/login")
def login(login_data: UserLogin, db = Depends(get_db)):
    """Authenticate credentials and return a JWT access token."""
    user = db.users.find_one({"email": login_data.email})
    if not user or not verify_password(login_data.password, user.get("password_hash")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    if not user.get("is_active"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated"
        )

    user = serialize_user(user)

    # Issue access token
    access_token = create_access_token(
        data={"sub": user["email"], "role": user["role"]}
    )
    
    log_audit(db, user["id"], "LOGIN", "users", user["id"], f"Successful login from email={user['email']}")
    
    response_data = {
        "access_token": access_token,
        "token_type": "bearer",
        "id": user["id"],
        "role": user["role"],
        "name": user["name"],
        "email": user["email"],
        "village_id": user.get("village_id"),
        "area_id": user.get("area_id"),
        "subdistrict_id": user.get("subdistrict_id"),
        "clinic_id": user.get("clinic_id")
    }
    if user.get("patient_id"):
        response_data["patient_id"] = user.get("patient_id")
        
    return response_data


@router.get("/me", response_model=UserSchema)
def get_me(current_user: dict = Depends(get_current_user)):
    """Get profile details of the current logged-in user."""
    return current_user
