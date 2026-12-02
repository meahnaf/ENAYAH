from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from typing import List
from app.core.database import get_db
from app.crud.qc_release import process_qc_import_rows, get_qc_releases
from app.schemas.qc_release import QCImportResult
from app.core.deps import get_current_active_user, require_role
from app.models.user import User as UserModel, UserRole
import csv
import io

router = APIRouter()


@router.post("/import", response_model=QCImportResult)
async def import_qc_data(
    data: str,  # CSV or tab-separated text from paste
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    """
    Import QC release data from pasted Excel/CSV text.
    Format: Control Number, Item Code, Release Code (optional), Released Quantity
    """
    # Parse the pasted data
    lines = data.strip().split('\n')
    if not lines:
        return QCImportResult(
            total_processed=0,
            new_records=0,
            updated_records=0,
            skipped_records=0,
            errors=["No data provided"]
        )
    
    # Split by tab or comma
    rows = []
    for line in lines:
        if '\t' in line:
            rows.append(line.split('\t'))
        else:
            rows.append(line.split(','))
    
    result = process_qc_import_rows(db, rows, current_user.id, source="paste")
    return result


@router.post("/import/csv", response_model=QCImportResult)
async def import_qc_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(require_role(UserRole.QC, UserRole.SUPERVISOR, UserRole.ADMIN))
):
    """
    Import QC release data from uploaded CSV file.
    """
    filename = (file.filename or "").lower()
    if not filename.endswith(('.csv', '.txt', '.xlsx')):
        raise HTTPException(status_code=400, detail="File must be CSV, TXT or XLSX")
    
    content = await file.read()
    if filename.endswith('.xlsx'):
        try:
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            rows = [["" if value is None else str(value) for value in row]
                    for row in workbook.active.iter_rows(values_only=True)]
            workbook.close()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Could not read the Excel workbook") from exc
    else:
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="CSV/TXT file must be UTF-8 encoded") from exc
        rows = list(csv.reader(io.StringIO(text)))
    
    result = process_qc_import_rows(db, rows, current_user.id, source="csv")
    return result


@router.get("/")
async def get_qc_records(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_active_user)
):
    """Get QC release records."""
    records = get_qc_releases(db, skip=skip, limit=limit)
    return records
