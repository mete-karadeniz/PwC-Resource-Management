"""Reading uploaded Excel and CSV files row by row, and making the Excel templates that go with them."""

import csv
import io
import zipfile
from datetime import date, datetime

from flask import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

FILE_LIMIT = 4 * 1024 * 1024
ROW_LIMIT = 10000
COLUMN_LIMIT = 200  # A file may claim 16,000 columns on every row.
LISTED_ROWS = 2000  # As far down as the lists to choose from reach in a template.


# ============ READING ============


def file_rows(content, name, sheet_name=None):
    """(line number, cells) of a CSV file, or of one sheet of an Excel file: the named one, else the first."""
    if not content or len(content) > FILE_LIMIT:
        raise ValueError('Boş olmayan, en fazla 4 MB boyutunda bir dosya seç.')
    if name.lower().endswith('.csv'):
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ValueError('CSV dosyasını UTF-8 biçiminde kaydet ya da Excel dosyasını doğrudan yükle.') from None
        if '\x00' in text:
            raise ValueError('Geçersiz CSV dosyası.')
        first = next((line for line in text.splitlines() if line.strip()), '')
        separator = ';' if first.count(';') >= first.count(',') else ','
        reader = csv.reader(io.StringIO(text, newline=''), delimiter=separator, strict=True)
        try:
            for row in reader:
                yield reader.line_num, row
        except csv.Error:
            raise ValueError(f'Satır {reader.line_num}: CSV okunamadı.') from None
        return
    if not name.lower().endswith('.xlsx'):
        raise ValueError('Excel (.xlsx) veya CSV dosyası seç.')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as packed:
            large = sum(item.file_size for item in packed.infolist()) > 100 * 1024 * 1024
        book = None if large else load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise ValueError('Excel dosyası açılamadı. Şifreliyse şifresini kaldır, .xlsx olarak kaydet.') from None
    if large:
        raise ValueError('Dosyanın içi çok büyük. Yalnızca yüklenecek satırları bırakıp tekrar dene.')
    try:
        sheet = book[sheet_name] if sheet_name in book.sheetnames else book.worksheets[0]
        for number, row in enumerate(sheet.iter_rows(max_col=COLUMN_LIMIT, values_only=True), 1):
            if number > 5 * ROW_LIMIT:
                break
            yield number, row
    finally:
        book.close()


def cell_text(value):
    """What a cell says, on one line. Excel keeps codes such as 12345 as numbers."""
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (date, datetime)):
        value = f'{value:%d.%m.%Y}'
    return ' '.join(str(value).split())


# ============ TEMPLATES ============


def fill_sheet(sheet, labels, widths, rows=()):
    sheet.append(labels)
    for cell, width in zip(sheet[1], widths):
        cell.font, cell.fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', start_color='B93B08')
        cell.alignment = Alignment(vertical='center')
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.row_dimensions[1].height = 22
    sheet.freeze_panes = 'A2'
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = 's'  # A name that starts with "=" is still a name.


def template(name, title, columns, lists=(), guide=(), formats=None):
    """An Excel file to fill in.

    columns: [(heading, width)]; lists: [(sheet, [(heading, width)], rows, headings that choose from its first column)];
    guide: [(heading, explanation)]; formats: {heading: number format}.
    """
    book = Workbook()
    sheet = book.active
    sheet.title = title
    labels = [label for label, _ in columns]
    fill_sheet(sheet, labels, [width for _, width in columns])
    letter = {label: get_column_letter(i) for i, label in enumerate(labels, 1)}
    for source, heads, rows, targets in lists:
        rows = list(rows)
        fill_sheet(book.create_sheet(source), [h for h, _ in heads], [w for _, w in heads], rows)
        if not rows:
            continue
        pick = DataValidation(type='list', formula1=f"='{source}'!$A$2:$A${len(rows) + 1}", allow_blank=True)
        pick.showErrorMessage = False  # Several units, a mail address or a code may be typed instead.
        for target in targets:
            pick.add(f'{letter[target]}2:{letter[target]}{LISTED_ROWS}')
        sheet.add_data_validation(pick)
    for label, form in (formats or {}).items():
        for row in range(2, 501):
            sheet[f'{letter[label]}{row}'].number_format = form
    if guide:
        page = book.create_sheet('Açıklama')
        fill_sheet(page, ('Sütun', 'Ne yazılır'), (24, 105), guide)
    output = io.BytesIO()
    book.save(output)
    return Response(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="{name}.xlsx"', 'Cache-Control': 'no-store'},
    )
