import csv
import io
import os
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from fastapi import HTTPException, UploadFile
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ConfigDict, ValidationError

from backend import ml
from backend.schemas import CustomerInput

MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 5_000_000))
MAX_ROWS = int(os.getenv("MAX_UPLOAD_ROWS", 10_000))
MAX_COLUMNS = 100
COLUMNS = ["customerID", *ml.features]


class BatchCustomerInput(CustomerInput):
    model_config = ConfigDict(allow_inf_nan=False)


def upload(file: UploadFile):
    filename = (file.filename or "").replace(chr(92), "/").rsplit("/", 1)[-1]
    if not filename or len(filename) > 150 or any(ord(char) < 32 for char in filename):
        raise HTTPException(422, "Invalid filename")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "Upload exceeds byte limit")
    return filename, content


def workbook_rows(content):
    stream = io.BytesIO(content)
    with ZipFile(stream) as archive:
        if len(archive.infolist()) > 200 or sum(item.file_size for item in archive.infolist()) > 40_000_000:
            raise HTTPException(413, "Workbook exceeds expanded size limit")
    workbook = load_workbook(stream, read_only=True, data_only=False, keep_links=False)
    try:
        sheet = workbook.worksheets[0]
        sheet.reset_dimensions()
        for row in sheet.iter_rows(max_col=MAX_COLUMNS + 1):
            yield [cell.value for cell in row], any(cell.data_type == "f" for cell in row)
    finally:
        workbook.close()


def read(filename, content):
    extension = filename.lower().rsplit(".", 1)[-1]
    try:
        if extension == "csv":
            iterator = ((row, False) for row in csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True))
        elif extension == "xlsx":
            iterator = workbook_rows(content)
        else:
            raise HTTPException(422, "Expected CSV or XLSX")
        header, formula = next(iterator)
        if extension == "xlsx":
            while header and header[-1] is None:
                header.pop()
        if formula or not header or len(header) > MAX_COLUMNS or any(
            not isinstance(value, str) or not value.strip() or len(value) > 150 for value in header
        ):
            raise ValueError
        headers = [value.strip() for value in header]
        if len(set(headers)) != len(headers):
            raise ValueError
        records = []
        for number, (row, formula) in enumerate(iterator, 2):
            if number > MAX_ROWS + 1:
                raise HTTPException(413, "Upload exceeds row limit")
            if extension == "xlsx" and not any(value is not None for value in row[len(headers):]):
                row = row[:len(headers)]
            records.append((number, dict(zip(headers, row)), formula or len(row) != len(headers)))
        if not records:
            raise ValueError
        return headers, records
    except (UnicodeError, csv.Error, ValueError, StopIteration, BadZipFile, KeyError, OSError,
            SyntaxError, InvalidFileException, DefusedXmlException, IndexError, TypeError) as exc:
        raise HTTPException(422, "Malformed upload or invalid headers") from exc


def validate(headers, rows, mapping):
    if set(mapping) != set(COLUMNS) or len(set(mapping.values())) != len(mapping) or not set(mapping.values()) <= set(headers):
        raise HTTPException(422, "Provide a distinct source column for customerID and every model feature")
    valid, errors = [], []
    seen = set()
    for number, row, malformed in rows:
        external_id = str(row.get(mapping["customerID"]) or "").strip()
        if malformed:
            reason = "Formula or incorrect column count"
        elif not external_id or len(external_id) > 128 or any(ord(char) < 32 for char in external_id):
            reason = "Invalid customerID"
        elif external_id in seen:
            reason = "Duplicate customerID"
        else:
            values = {name: row.get(mapping[name]) for name in ml.features}
            # Reject spreadsheet booleans before Pydantic's numeric coercion.
            values = {name: "invalid" if isinstance(value, bool) else value for name, value in values.items()}
            if values["TotalCharges"] is None or str(values["TotalCharges"]).strip() == "":
                values["TotalCharges"] = None
            try:
                data = BatchCustomerInput.model_validate(values).model_dump()
                invalid = [name for name, choices in ml.categories.items() if data[name] not in choices]
                if invalid:
                    reason = "Unknown category in " + ", ".join(invalid)
                else:
                    seen.add(external_id)
                    valid.append((number, external_id, data))
                    continue
            except ValidationError as exc:
                reason = "Invalid or missing field: " + ", ".join(str(error["loc"][0]) for error in exc.errors())
        errors.append({"row": number, "customerID": external_id[:128], "reason": reason})
    return valid, errors
