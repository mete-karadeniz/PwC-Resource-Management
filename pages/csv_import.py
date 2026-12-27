"""Adding and updating many people or engagements from a CSV file."""

import csv
import io
from secrets import compare_digest

from flask import Response, abort, flash, redirect, render_template, request, session, url_for

from access import get_active_titles, get_active_units, ws_id
from bookings import admin_required, lock_booking_writes
from core import app
from database import db
from features import all_skills, set_skills
from models import ENGAGEMENT_ROLES, Engagement, Person
from pages.records import ENGAGEMENT_STATUSES, PERSON_TEXT
from pages.shared import clean_text, get_unit_label, import_key


# CSV headings per record type. Order, case, spaces and underscores in the file do not matter.
IMPORT_SPECS = {
    'people': dict(
        endpoint='manage_people',
        label='kişi',
        columns={
            'name': 'Name',
            'email': 'Mail',
            'guid': 'Guid',
            'title': 'Title',
            'title_short': 'Title Short',
            'title_2': 'Title 2',
            'city': 'City',
            'units': 'Unit',
            'skills': 'Skills',
        },
    ),
    'engagements': dict(
        endpoint='manage_engagements',
        label='engagement',
        columns={
            'name': 'Engagement Name',
            'client': 'Client Name',
            **ENGAGEMENT_ROLES,
            'ipower_code': 'iPower Code',
            'units': 'Unit',
            'status': 'Status',
        },
    ),
}


IMPORT_ALIASES = {'name': 'name', 'client': 'client', 'email': 'email', 'e-mail': 'email', 'units': 'units'}


IMPORT_LIMIT = 4 * 1024 * 1024


IMPORT_ROWS = 10000


@app.get('/admin/bulk-import/<kind>/template')
@admin_required
def bulk_import_template(kind):
    spec = IMPORT_SPECS.get(kind)
    if not spec:
        abort(404)
    output = io.StringIO(newline='')
    csv.writer(output, delimiter=';').writerow(
        [label for key, label in spec['columns'].items() if key != 'skills' or all_skills()]
    )
    return Response(
        output.getvalue().encode('utf-8-sig'),
        content_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{kind}-template.csv"', 'Cache-Control': 'no-store'},
    )


def parse_reference_csv(content, columns):
    if not content or len(content) > IMPORT_LIMIT:
        raise ValueError('Boş olmayan, en fazla 4 MB boyutunda bir CSV seçin.')
    text = content.decode('utf-8-sig')
    if '\x00' in text:
        raise ValueError('Geçersiz CSV dosyası.')
    first = next((line for line in text.splitlines() if line.strip()), '')
    separator = ';' if first.count(';') >= first.count(',') else ','
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=separator, strict=True)
    header = next((row for row in reader if any(cell.strip() for cell in row)), [])
    plain = lambda value: import_key(value).replace(' ', '').replace('_', '')
    known = {plain(label): key for key, label in columns.items()} | {
        alias: key for alias, key in IMPORT_ALIASES.items() if key in columns
    }
    while header and not header[-1].strip():
        header.pop()
    keys = [known.get(plain(cell)) for cell in header]
    if None in keys:
        raise ValueError(
            f'"{header[keys.index(None)].strip()}" sütunu tanınmadı. Kullanılabilecek sütunlar: '
            + ', '.join(columns.values())
        )
    if len(set(keys)) != len(keys):
        raise ValueError('Aynı sütun iki kez yazılmış.')
    if 'name' not in keys:
        raise ValueError(f'"{columns["name"]}" sütunu zorunlu.')
    rows = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(rows) >= IMPORT_ROWS:
            raise ValueError(f'Bir dosyada en fazla {IMPORT_ROWS:,} kayıt yüklenebilir.'.replace(',', '.'))
        if any(cell.strip() for cell in row[len(keys) :]) or len(row) < len(keys):
            raise ValueError(f'Satır {reader.line_num}: sütun sayısı başlıkla eşleşmiyor.')
        rows.append((reader.line_num, {key: ' '.join(cell.split()) for key, cell in zip(keys, row)}))
    if not rows:
        raise ValueError('Şablonda yüklenecek veri satırı bulunamadı.')
    return rows


class ImportMatcher:
    """Finds the saved record of a CSV row by its identifiers, then by name. Works on memory only."""

    def __init__(self, records, identifiers):
        self.identifiers, self.names, self.index, self.used = identifiers, {}, {key: {} for key in identifiers}, set()
        for record in records:
            self.add(record)

    def add(self, record):
        self.names.setdefault(import_key(record.name), []).append(record)
        self.add_ids(record)

    def add_ids(self, record):
        for key in self.identifiers:
            value = import_key(getattr(record, key))
            if value and record not in self.index[key].setdefault(value, []):
                self.index[key][value].append(record)

    def by_id(self, key, value):
        return self.index[key].get(import_key(value), [])

    def find(self, row, narrow):
        given = {key: row[key] for key in self.identifiers if row.get(key)}
        found = {id(record): record for key, value in given.items() for record in self.by_id(key, value)}
        if len(found) > 1:
            raise ValueError(f'{", ".join(self.identifiers[key] for key in given)} birden fazla kayda ait.')
        conflict = lambda record: next(
            (
                key
                for key in given
                if getattr(record, key) and import_key(getattr(record, key)) != import_key(given[key])
            ),
            None,
        )
        if found:
            record = next(iter(found.values()))
            # The strongest identifier may keep its record while weaker ones, such as a mail address, change.
            if next(iter(given)) == conflict(record):
                raise ValueError(f'{record.name} kaydının {self.identifiers[conflict(record)]} bilgisi farklı.')
            return record
        same = [record for record in self.names.get(import_key(row['name']), []) if not conflict(record)]
        for test in narrow:
            if len(same) > 1 or test is narrow[0]:
                same = [record for record in same if test(record)]
        if len(same) > 1:
            raise ValueError(
                f'"{row["name"]}" adında birden fazla kayıt var; {" veya ".join(self.identifiers.values())} yaz.'
            )
        return same[0] if same else None

    def use(self, record):
        if id(record) in self.used:
            raise ValueError('bu kayıt dosyada tekrarlanıyor.')
        self.used.add(id(record))


@app.post('/admin/bulk-import/<kind>')
@admin_required
def bulk_import(kind):
    spec = IMPORT_SPECS.get(kind)
    if not spec:
        abort(404)
    target = url_for(spec['endpoint'])
    if request.content_length is not None and request.content_length > IMPORT_LIMIT + 65536:
        flash('Dosya en fazla 4 MB olmalı.', 'error')
        return redirect(target, code=303)
    submitted = request.form.get('csrf_token', '')
    expected = session.get('bulk_import_token')
    if not expected or not compare_digest(submitted.encode('utf-8'), expected.encode('utf-8')):
        abort(403)
    upload = request.files.get('file')
    if not upload or not upload.filename.lower().endswith('.csv'):
        flash('Excel dosyanızı CSV UTF-8 olarak kaydedip yükleyin.', 'error')
        return redirect(target, code=303)
    try:
        rows = parse_reference_csv(upload.stream.read(IMPORT_LIMIT + 1), spec['columns'])
    except UnicodeDecodeError:
        flash('Dosyayı CSV UTF-8 biçiminde kaydedip tekrar yükleyin.', 'error')
        return redirect(target, code=303)
    except (csv.Error, ValueError) as exc:
        flash(f'CSV okunamadı: {exc}', 'error')
        return redirect(target, code=303)
    lock_booking_writes()
    wid, people = ws_id(), kind == 'people'
    staff = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=wid).all()
    persons = ImportMatcher(staff, {'guid': 'Guid', 'email': 'Mail'})
    records = (
        persons
        if people
        else ImportMatcher(
            Engagement.query.options(db.selectinload(Engagement.units)).filter_by(workspace_id=wid).all(),
            {'ipower_code': 'iPower Code'},
        )
    )
    units = {import_key(u.short_name): u.short_name for u in get_active_units()}
    titles = {import_key(t.name): t.name for t in get_active_titles()}
    statuses = {import_key(status): status for status in ENGAGEMENT_STATUSES}
    unknown, errors, added, updated = {}, [], 0, 0

    def listed(options, value, label):
        if import_key(value) not in options:
            unknown.setdefault(label, set()).add(value)
            raise ValueError(f'"{value}" Ayarlar’daki aktif {label} listesinde yok.')
        return options[import_key(value)]

    def person_id(value, label):
        found = (
            persons.by_id('guid', value) or persons.by_id('email', value) or persons.names.get(import_key(value), [])
        )
        if len(found) != 1:
            raise ValueError(
                f'{label}: "{value}" '
                + ('adında birden fazla kişi var; mail adresini yaz.' if found else 'kişi listesinde yok.')
            )
        return found[0].id

    def load(row):
        """Applies one row and returns whether it was new or changed. Empty cells leave the saved value as it is."""
        if not row['name']:
            raise ValueError('isim zorunlu.')
        row = {key: value for key, value in row.items() if value}
        abilities = [name.strip() for name in row.pop('skills', '').split('|') if name.strip()] if people else []
        codes = [
            listed(units, code.strip(), get_unit_label().lower())
            for code in row.pop('units', '').split('|')
            if code.strip()
        ]
        if people:
            title = listed(titles, row['title'], 'unvan') if 'title' in row else None
            record = persons.find(row, [lambda r: not title or r.title == title])
            values = {
                key: clean_text(row, key, label, limit)
                for key, (label, limit) in {'name': ('Name', 100), **PERSON_TEXT}.items()
                if key in row
            }
            if title:
                values['title'] = title
            elif record is None:
                raise ValueError('yeni kişi için Title zorunlu.')
        else:
            if 'status' in row and import_key(row['status']) not in statuses:
                raise ValueError('durum Active, Pipeline veya Completed olmalı.')
            record = records.find(
                row,
                [
                    lambda r: 'client' not in row or import_key(r.client) == import_key(row['client']),
                    lambda r: not codes or set(r.get_units()) == set(codes),
                ],
            )
            values = {
                key: clean_text(row, key, label, limit)
                for key, (label, limit) in {
                    'name': ('Engagement Name', 200),
                    'client': ('Client Name', 200),
                    'ipower_code': ('iPower Code', 50),
                }.items()
                if key in row
            }
            values |= {
                column: person_id(row[column], label) for column, label in ENGAGEMENT_ROLES.items() if column in row
            }
            if 'status' in row:
                values['status'] = statuses[import_key(row['status'])]
            if record is None and not codes:
                raise ValueError('yeni engagement için Unit zorunlu.')
        if record is None:
            record = (
                Person(workspace_id=wid, is_active=True, **values)
                if people
                else Engagement(workspace_id=wid, units=codes, **{'client': '', 'status': 'Active', **values})
            )
            if people:
                record.set_departments(codes)
                if abilities:
                    set_skills(record, abilities)
            records.use(record)
            db.session.add(record)
            records.add(record)
            return 'added'
        records.use(record)
        for key, value in values.items():
            setattr(record, key, value)
        records.add_ids(record)
        if abilities:
            set_skills(record, abilities)
        if codes and people:
            record.set_departments(codes)
        elif codes:
            record.set_units(codes)
        return 'updated' if db.session.is_modified(record) else 'same'

    with db.session.no_autoflush:
        for line, row in rows:
            try:
                result = load(row)
                added += result == 'added'
                updated += result == 'updated'
            except ValueError as exc:
                errors.append(f'Satır {line}: {exc}')
    if errors:
        db.session.rollback()
        # Keep feedback out of the signed session cookie even for large rejected batches.
        return render_template(
            'bulk_import_errors.html',
            errors=errors[:50],
            error_count=len(errors),
            back_url=target,
            unknown={label: sorted(values)[:40] for label, values in unknown.items()},
        ), 400
    db.session.commit()
    same = len(rows) - added - updated
    flash(
        f'{added} {spec["label"]} eklendi, {updated} kayıt güncellendi'
        + (f', {same} kayıt zaten aynıydı.' if same else '.'),
        'success',
    )
    return redirect(target, code=303)
