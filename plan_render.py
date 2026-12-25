"""Plan tablolarının hücre HTML'i.

Bir planda yüz binlerce hücre olabildiği için hücreler Jinja döngüsü yerine burada üretilir.
JavaScript bu hücrelerin sınıf ve data-* alanlarına dayanır; alan adlarını birlikte değiştirin.
"""
import json

from markupsafe import Markup, escape


def booking_cells(person_id, engagement_id, weeks, bookings, missing_hours, colors, type_labels, editable):
    """Engagement Planı ve ünite ekranında bir kişi–iş satırının hafta hücreleri."""
    ids = f'data-person-id="{person_id}" data-engagement-id="{engagement_id}" data-week="'
    click = ' onclick="openCellEdit(this)"' if editable else ''
    empty_start = f'<td class="gantt-cell" {ids}'
    empty_end = ('" data-hours="0" data-booking-missing="0" data-booking-type="final" data-booking-note=""'
                 f'{click}></td>')
    out = []
    for week in weeks:
        b = bookings.get(week)
        if b is None:
            out.append(f'{empty_start}{week}{empty_end}')
            continue
        missing = missing_hours.get(b.id, 0)
        css, title, text = 'gantt-cell', '', ''
        if b.hours > 0:
            css += f" booked cell-{colors.get((person_id, week), 'green')} booking-type-{b.booking_type}"
            if missing:
                css += ' booking-unallocated'
            if b.note:
                css += ' booking-has-note'
            if missing or b.note or b.booking_type != 'final':
                title = type_labels[b.booking_type]
                if missing:
                    title += f' · {missing:g} saat henüz günlere dağıtılmadı'
                if b.note:
                    title += ' · Booking notu var'
                title = f' title="{title}"'
            text = f'{b.hours:g}'.replace('.', ',')
        out.append(f'<td class="{css}" {ids}{week}" data-hours="{b.hours}" data-booking-missing="{missing}"'
                   f' data-booking-type="{b.booking_type}" data-booking-note="{escape(b.note or "")}"{title}{click}>{text}</td>')
    return Markup(''.join(out))


def team_cell(person_id, person_name, index, column, cell, day_colors, color):
    """Ekip Planı'nda bir kişinin tek hafta hücresi. Kişi ve iş sayısı dışında boş hücreler aynıdır."""
    total, unallocated, remaining = cell['total'], cell['unallocated'], cell['remaining']
    css = 'gantt-cell'
    if total:
        css += f' booked cell-{color}'
    if unallocated > 0:
        css += ' booking-unallocated'
    kinds = {b.booking_type for b, _ in cell['bookings']}
    if len(kinds) == 1:
        css += f' booking-type-{kinds.pop()}'
    pending = f' · {unallocated:g} saat henüz günlere dağıtılmadı' if unallocated > 0 else ''
    key = button = ''
    if cell['bookings']:
        detail = f'{person_id}-{index}'
        key = f' data-av-key="{detail}"'
        button = (f'<button class="av-detail" data-detail="{detail}" type="button" aria-label="{escape(person_name)} · '
                  f'{column["label"]} booking detayı{pending}">{f"{total:g}".replace(".", ",")}</button>')
    return (f'<td class="{css}" data-week="{column["week"]}" data-job-count="{cell["job_count"]}" data-scale-hours="{total}"'
            f' data-scale-cap="{column["cap"]}" data-av-daily=\'{json.dumps(cell["daily"])}\' data-av-colors=\'{json.dumps(day_colors)}\''
            f' data-av-unallocated="{unallocated}" data-av-over="{1 if remaining < 0 else 0}"'
            f' title="{abs(remaining):g} sa {"aşım" if remaining < 0 else "boş"}{pending}"{key}>{button}</td>')


def team_detail(cell, days):
    """Booking detay penceresinin verisi; formu availability.js açılınca kurar."""
    return [f"{cell['total']:g}", f"{cell['unallocated']:g}", [
        [b.engagement_id, str(b.hours), b.booking_type, b.note or '', 1 if b.block_start else 0,
         [f'{allocation.get(d, 0):g}' for d in days], f'{round(b.hours - sum(allocation.values()), 2):g}']
        for b, allocation in cell['bookings']]]
