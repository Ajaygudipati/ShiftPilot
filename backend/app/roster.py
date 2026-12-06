from datetime import date, datetime
from io import BytesIO
from pathlib import PurePath
import re

from fastapi import HTTPException, UploadFile
from openpyxl import load_workbook
import xlrd


def _text(value):
    if value is None: return ""
    if isinstance(value, (datetime, date)): return value.isoformat()[:10]
    return str(value).strip()


def _is_date_header(value):
    if isinstance(value, (datetime, date)):
        return True
    text = _text(value)
    if re.fullmatch(r"\d{1,2}-[A-Za-z]{3}", text):
        try:
            datetime.strptime(text + " 2000", "%d-%b %Y")
            return True
        except ValueError:
            return False
    for fmt in ("%d-%b-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            datetime.strptime(text, fmt)
            return True
        except ValueError:
            continue
    return False


def _read_book(raw: bytes, suffix: str):
    if suffix == ".xlsx":
        book=load_workbook(BytesIO(raw),read_only=True,data_only=True)
        return {sheet.title:[list(row) for row in sheet.iter_rows(values_only=True)] for sheet in book.worksheets}
    book=xlrd.open_workbook(file_contents=raw)
    output={}
    for sheet in book.sheets():
        rows=[]
        for r in range(sheet.nrows):
            row=[]
            for c in range(sheet.ncols):
                cell=sheet.cell(r,c)
                row.append(xlrd.xldate.xldate_as_datetime(cell.value,book.datemode) if cell.ctype==xlrd.XL_CELL_DATE else cell.value)
            rows.append(row)
        output[sheet.name]=rows
    return output


async def preview_workbook(file: UploadFile, sheet_name: str | None = None, header_row: int | None = None,
                          alias_column: int | None = None, shift_columns: list[int] | None = None,
                          name_column: int | None = None):
    suffix=PurePath(file.filename or "").suffix.lower()
    if suffix not in {".xlsx",".xls"}: raise HTTPException(415,"Upload an .xlsx or .xls workbook.")
    raw=await file.read()
    if len(raw)>15*1024*1024: raise HTTPException(413,"Workbook must be smaller than 15 MB.")
    try:
        sheets=_read_book(raw,suffix)
        if not sheets: raise HTTPException(422,"Workbook has no worksheets.")
        selected=sheet_name or next(iter(sheets))
        if selected not in sheets: raise HTTPException(422,"Selected worksheet was not found in this workbook.")
        rows=sheets[selected]
    except HTTPException: raise
    except Exception as exc: raise HTTPException(422,"Could not read this workbook. Check that the file is valid and not password protected.") from exc

    detected=None
    # Matrix roster: Date row, Day row, analyst aliases below, dates across columns.
    for r,row in enumerate(rows[:30]):
        labels=[_text(x).lower() for x in row]
        date_cols=[i for i,x in enumerate(row) if _is_date_header(x)]
        if labels and labels[0] in {"date","dates"} and len(date_cols)>=7:
            for data_idx in range(r+1,min(len(rows),r+6)):
                if _text(rows[data_idx][0]).lower().startswith("v-"):
                    detected=(r,0,None,date_cols,data_idx); break
            if detected: break
    # Directory/table roster with Alias and Full Name labels.
    if not detected:
        for r,row in enumerate(rows[:30]):
            labels=[_text(x).lower() for x in row]
            alias=next((i for i,x in enumerate(labels) if any(k in x for k in ("alias","analyst","employee","resource"))),None)
            name=next((i for i,x in enumerate(labels) if any(k in x for k in ("full name","analyst name","name"))),None)
            dates=[i for i,x in enumerate(row) if _is_date_header(x)]
            if alias is not None and (name is not None or dates): detected=(r,alias,name,dates,r+1); break

    mapped=header_row is not None and alias_column is not None and (name_column is not None or shift_columns is not None)
    data_start=None
    if not mapped and detected:
        header_row,alias_column,name_column,shift_columns,data_start=detected
        header_row+=1
        mapped=name_column is not None or bool(shift_columns)
    else:
        header_row=header_row or 1
    shift_columns=shift_columns or []
    analysts=[]
    if mapped:
        start=int(header_row)
        data_start=data_start if data_start is not None else start
        for row_idx in range(data_start,len(rows)):
            row=rows[row_idx]
            alias=_text(row[alias_column]) if alias_column<len(row) else ""
            if not alias: continue
            entries=[]
            for col in shift_columns:
                if col<0 or col>=len(row): continue
                header=rows[start-1]
                day=_text(header[col]) if col<len(header) else ""
                code=_text(row[col]).upper()
                if code: entries.append({"date":day,"code":code})
            name=_text(row[name_column]) if name_column is not None and name_column<len(row) else ""
            analysts.append({"alias":alias.strip(),"name":name,"entries":entries})
    header_idx=(int(header_row)-1) if mapped else min(max((header_row or 1)-1,0),max(len(rows)-1,0))
    columns=[_text(x) or f"Column {i+1}" for i,x in enumerate(rows[header_idx])] if rows else []
    return {"filename":file.filename,"sheets":list(sheets),"selected_sheet":selected,"columns":columns,
            "sample_rows":[[_text(x) for x in row] for row in rows[(data_start if mapped else 0):(data_start if mapped else 0)+8]],
            "mapping":{"status":"detected" if mapped else "manual_required","header_row":header_row,
                       "alias_column":alias_column,"name_column":name_column,"shift_columns":shift_columns},
            "analysts":analysts,"unmapped_aliases":[a["alias"] for a in analysts],
            "message":"Review this preview before importing." if mapped else "Could not identify the roster layout. Map the analyst column and optional date/shift columns, then preview again."}
