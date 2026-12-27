"""The look of the Excel export: a sheet that reads like the plan on the screen, and a table of the bookings behind it.

The page sends its grid as items [column, width, height, value, is header, colour, role]; role holds words such as
"month now", "id group block" or "cell away". This module only decides how they look.
"""

import re
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ACCENT, INK, MUTED, LINE, SOFT, PAPER = 'B73A05', '191B1F', '6B7480', 'DDE1E6', 'F3F5F7', 'FFFFFF'
TINTS = {
    'green': ('DDF5E4', '17603A'),
    'yellow': ('FFF3C4', '7A5200'),
    'red': ('FBDADA', '96201C'),
    'ghost': ('ECEEF1', '4B5563'),
    'stock': ('E3E9F7', '2F4B8F'),
    'job0': ('DCE8FB', '1F4B91'),
    'job1': ('DDF3E6', '1D6040'),
    'job2': ('FBE6D8', '8A3B0C'),
    'job3': ('EADFF8', '5B2E91'),
    'job4': ('D9F1F2', '0F5C63'),
    'jobs': ('E9EDF1', '3F4A57'),
}
LEGEND = [
    ('green', 'Kapasite uygun'),
    ('yellow', 'Kapasiteye yakın'),
    ('red', 'Kapasite aşıldı'),
    ('ghost', 'Ghost'),
    ('stock', 'Stok'),
]
FONT = 'Calibri'
CELL_LIMIT = 200000


class Painter:
    """Every look is built once and then shared, which keeps large plans fast."""

    def __init__(self, sheet):
        self.sheet, self.looks, self.spare = sheet, {}, sheet.parent.create_sheet('_')

    def __call__(
        self,
        row,
        column,
        value,
        *,
        color=INK,
        fill=None,
        bold=False,
        italic=False,
        size=10,
        align='left',
        valign='center',
        indent=0,
        border=None,
        pattern='solid',
        form='General',
    ):
        key = (color, fill, bold, italic, size, align, valign, indent, border, pattern, form)
        if key not in self.looks:
            model = self.spare.cell(1, len(self.looks) + 1)
            model.font = Font(name=FONT, size=size, bold=bold, italic=italic, color=color)
            model.alignment = Alignment(horizontal=align, vertical=valign, indent=indent, wrap_text=False)
            model.number_format = form
            if fill:
                model.fill = PatternFill(pattern, fgColor=fill, bgColor=PAPER)
            if border:
                line, top = (
                    Side(
                        style='dashed' if border == 'dashed' else 'thin', color='C3C9D1' if border == 'dashed' else LINE
                    ),
                    Side(style='medium', color='A9B1BC'),
                )
                model.border = Border(left=line, right=line, bottom=line, top=top if border == 'block' else line)
            self.looks[key] = model._style
        cell = self.sheet.cell(row, column, value)
        if isinstance(value, str):
            cell.data_type = 's'  # Text stays text, also when it starts with "=".
        cell._style = self.looks[key]  # Shared on purpose: nothing restyles a painted cell.
        return cell

    def done(self):
        self.sheet.parent.remove(self.spare)


def read_section(section, line, budget):
    """Checks one table of the page and returns its items; the page is not trusted."""
    label, grid, items = section.get('title', ''), section['rows'], []
    if not isinstance(label, str) or not isinstance(grid, list) or line + len(grid) > 12000:
        raise ValueError
    occupied = set()
    for ri, row in enumerate(grid):
        if not isinstance(row, list):
            raise ValueError
        for item in row:
            col, width, height, value, header, color, role = item if len(item) == 7 else (*item, '')
            if (
                not all(type(v) is int for v in (col, width, height))
                or not (
                    0 <= col < 2000
                    and 1 <= width <= 300
                    and col + width <= 2000
                    and 1 <= height <= 500
                    and ri + height <= len(grid)
                )
                or not isinstance(value, (str, int, float))
                or type(header) is not bool
                or not isinstance(color, str)
                or not isinstance(role, str)
                or not re.fullmatch(r'[a-z0-9 ]{0,60}', role)
            ):
                raise ValueError
            budget[0] -= width * height
            if budget[0] < 0:
                raise ValueError
            area = {(ri + y, col + x) for x in range(width) for y in range(height)}
            if occupied & area:
                raise ValueError
            occupied |= area
            items.append(
                (
                    ri,
                    col,
                    width,
                    height,
                    value[:2000] if isinstance(value, str) else value,
                    header,
                    color,
                    set(role.split()),
                )
            )
    return label[:250], len(grid), items


def look_of(value, header, color, role):
    """The style of one item, from what the page says about it."""
    if header and 'id' not in role:
        look = dict(bold=True, align='center', border='thin', fill=SOFT, color=INK)
        if 'month' in role:
            look.update(fill=ACCENT, color=PAPER)
        elif 'total' in role:
            look.update(fill=PAPER, color=ACCENT, size=9)
        elif 'week' in role:
            look.update(size=9, color=MUTED)
        elif 'idhead' in role:
            look.update(fill=ACCENT, color=PAPER, align='left', indent=1)
        if 'now' in role and 'month' not in role:
            look.update(fill='FBE3D6', color=ACCENT)
        return look
    edge = 'block' if 'block' in role else 'thin'
    if 'id' in role:
        return dict(
            align='left',
            indent=2 if 'sub' in role else 1,
            border=edge,
            bold=bool(role & {'group', 'person'}),
            color=MUTED if 'sub' in role else INK,
            fill=SOFT if 'person' in role else PAPER,
            valign='top' if role & {'group', 'top'} else 'center',
        )
    look = dict(align='center', border=edge, fill=SOFT if 'person' in role else PAPER)
    if color in TINTS:
        look.update(fill=TINTS[color][0], color=TINTS[color][1], bold='sub' not in role)
        if color in ('ghost', 'stock') and edge != 'block':
            look.update(border='dashed', italic=color == 'ghost')
    elif 'away' in role:
        look.update(fill='B9C0C9', pattern='lightUp')
    if 'job' in role:
        look.update(align='left', indent=1, bold=False)
    return look


def draw_view(book, view, sections):
    sheet = book.active
    sheet.title = 'Görünüm'
    paint, budget, widths = Painter(sheet), [CELL_LIMIT], {}
    paint(1, 1, view['title'], bold=True, size=18, color=ACCENT)
    paint(2, 1, view['subtitle'], color=MUTED)
    line, frozen = 6, None
    used_colors, last_column = set(), 1
    for section in sections:
        label, rows, items = read_section(section, line, budget)
        width = max((col + w for _, col, w, *_ in items), default=1)
        if label:
            for column in range(1, width + 1):
                paint(
                    line,
                    column,
                    label if column == 1 else None,
                    bold=True,
                    size=12,
                    fill='FBE3D6',
                    color=ACCENT,
                    indent=1 if column == 1 else 0,
                )
            sheet.row_dimensions[line].height = 24
            line += 1
        head = 0
        for ri, col, w, h, value, header, color, role in items:
            used_colors.add(color)
            if header and (ri == head or ri < head + 1) and 'id' not in role:
                head = max(head, ri + 1)
            paint(line + ri, col + 1, value if value != '' else None, **look_of(value, header, color, role))
            if w > 1 or h > 1:
                sheet.merge_cells(
                    start_row=line + ri, start_column=col + 1, end_row=line + ri + h - 1, end_column=col + w
                )
            if 'job' in role and col + w == width:
                sheet.cell(line + ri, width + 1, ' ')  # Keeps a long name from running out of the grid.
            if w == 1 and not {'job', 'sub'} & role or 'id' in role:
                kind = 'id' if role & {'id', 'idhead'} else 'cell'
                size = len(f'{value:g}' if isinstance(value, float) else str(value)) * (
                    1.12 if kind == 'id' or header else 1.05
                ) + (3.5 if kind == 'id' else 2)
                before = widths.get(col, (kind, 0))
                widths[col] = ('id' if 'id' in (kind, before[0]) else kind, max(before[1], size))
        for ri in range(rows):
            sheet.row_dimensions[line + ri].height = 20 if ri < head else 18
        if frozen is None:
            ids = max((col + w for _, col, w, _, _, header, _, role in items if role & {'id', 'idhead'}), default=1)
            frozen = (line + head, ids, line + head - 1, line)
        last_column = max(last_column, width)
        line += rows + 1
    # The colours that occur, explained above the grid.
    column = 1
    for color, name in LEGEND:
        if color in used_colors:
            fill, ink = TINTS[color]
            paint(
                4,
                column,
                name,
                fill=fill,
                color=ink,
                size=9,
                align='center',
                border='dashed' if color in ('ghost', 'stock') else 'thin',
                italic=color == 'ghost',
            )
            # Narrow week columns share one label.
            span = 1
            while span < 8 and sum(widths.get(column - 1 + i, ('cell', 7))[1] for i in range(span)) < 18:
                span += 1
            if span > 1:
                sheet.merge_cells(start_row=4, start_column=column, end_row=4, end_column=column + span - 1)
            column += span
    for col in range(last_column):
        kind, size = widths.get(col, ('cell', 8))
        sheet.column_dimensions[get_column_letter(col + 1)].width = (
            min(46, max(13, size)) if kind == 'id' else min(24, max(6.5, size))
        )
    sheet.row_dimensions[1].height, sheet.row_dimensions[2].height, sheet.row_dimensions[4].height = 28, 18, 18
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 90
    sheet.sheet_properties.tabColor = ACCENT
    if frozen:
        top, ids, title_row, first = frozen
        sheet.freeze_panes = sheet.cell(top, ids + 1)
        sheet.print_title_rows = f'{first}:{title_row}'
    prepare_print(sheet)
    paint.done()


def draw_records(book, labels, records):
    """The bookings as a real Excel table: sortable, filterable and ready for a pivot."""
    sheet = book.create_sheet('Booking verisi')
    paint, widths = Painter(sheet), [len(label) + 5 for label in labels]
    for c, label in enumerate(labels, 1):
        paint(1, c, label, bold=True, color=PAPER, fill=ACCENT, indent=1)
    for r, values in enumerate(records, 2):
        for c, value in enumerate(values, 1):
            number = isinstance(value, (int, float))
            paint(
                r,
                c,
                value,
                align='center' if number or isinstance(value, date) else 'left',
                indent=0 if number or isinstance(value, date) else 1,
                form='dd/mm/yyyy' if isinstance(value, date) else 'General;-General;"–"' if number else 'General',
                border='thin',
            )
            if isinstance(value, str) and r < 2000:
                widths[c - 1] = max(widths[c - 1], len(value) * 1.08 + 3)
    for c, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(c)].width = min(48, width)
    sheet.row_dimensions[1].height = 24
    sheet.freeze_panes = 'B2'
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 90
    if records:
        table = Table(displayName='Bookingler', ref=f'A1:{get_column_letter(len(labels))}{len(records) + 1}')
        table.tableStyleInfo = TableStyleInfo(name='TableStyleLight1', showRowStripes=False)
        sheet.add_table(table)
    sheet.print_title_rows = '1:1'
    prepare_print(sheet)
    paint.done()


def prepare_print(sheet):
    sheet.page_setup.orientation, sheet.page_setup.paperSize = 'landscape', sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_margins.left = sheet.page_margins.right = 0.4
    sheet.oddFooter.left.text, sheet.oddFooter.right.text = '&A', '&P / &N'


def describe(view, page, mode, weeks, records):
    """Title and subtitle: what is shown, for which weeks, how much, and when it was made."""
    view = view if isinstance(view, dict) else {}
    text = lambda key, fallback: (
        ' '.join(view[key].split())[:120] if isinstance(view.get(key), str) and view[key].strip() else fallback
    )
    parts = [
        text('mode', ''),
        text('scale', ''),
        f'{weeks[0]:%d/%m/%Y} – {weeks[-1]:%d/%m/%Y} haftaları' if weeks else '',
        f'{len({r.person_id for r in records})} kişi',
        f'{len({r.engagement_id for r in records})} engagement',
        f'{sum(r.hours for r in records):,.0f} saat'.replace(',', '.'),
        f'{datetime.now():%d/%m/%Y %H:%M} tarihinde alındı',
    ]
    return dict(
        title=text('title', 'Ekip Planı' if page == 'availability' else 'Engagement Planı'),
        subtitle='  ·  '.join(filter(None, parts)),
    )


def new_book():
    return Workbook()
