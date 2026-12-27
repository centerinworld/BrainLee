from fastapi import APIRouter, HTTPException
from worklog_reader import dates as list_dates, read_day
router=APIRouter()
@router.get('/dates')
def worklog_dates(): return {'dates':list_dates()}
@router.get('/{date_text}')
def worklog_day(date_text:str):
    if len(date_text)!=10: raise HTTPException(400,'date must be YYYY-MM-DD')
    return read_day(date_text)
