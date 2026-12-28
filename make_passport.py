# -*- coding: utf-8 -*-
"""Создаёт Паспорт предпринимательского проекта «Облачный компьютер» в формате Word."""
import docx
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

FONT = "Times New Roman"

def set_font(run, size=12, bold=False, italic=False, color=None):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), FONT)
    rFonts.set(qn("w:hAnsi"), FONT)
    rFonts.set(qn("w:eastAsia"), FONT)
    rFonts.set(qn("w:cs"), FONT)
    if color:
        run.font.color.rgb = RGBColor(*color)

def add_para(doc, text, size=12, bold=False, italic=False, align=None, space_after=6, color=None):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    r = p.add_run(text)
    set_font(r, size=size, bold=bold, italic=italic, color=color)
    return p

def add_para_rich(doc, parts, size=12, align=None, space_after=6):
    """parts: list of (text, bold) tuples."""
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    for text, bold in parts:
        r = p.add_run(text)
        set_font(r, size=size, bold=bold)
    return p

def shade_cell(cell, color="D9E2F3"):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)

def set_cell_margins(cell, top=80, bottom=80, left=120, right=120):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for tag, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        el = OxmlElement(f"w:{tag}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        tcMar.append(el)
    tcPr.append(tcMar)

def cell_text(cell, text, size=12, bold=False, align=None):
    cell.text = ""
    p = cell.paragraphs[0]
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.space_before = Pt(2)
    r = p.add_run(text)
    set_font(r, size=size, bold=bold)
    return p

def cell_rich(cell, parts, size=12):
    """parts: list of (text, bold). Returns first paragraph."""
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.space_before = Pt(2)
    for text, bold in parts:
        r = p.add_run(text)
        set_font(r, size=size, bold=bold)
    return p

def cell_multiline(cell, lines, size=12):
    """lines: list of (text, bold) tuples or plain strings."""
    cell.text = ""
    first = True
    for item in lines:
        if isinstance(item, tuple):
            parts = [item]
        else:
            parts = [(item, False)]
        if first:
            p = cell.paragraphs[0]
            first = False
        else:
            p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.space_before = Pt(0)
        for text, bold in parts:
            r = p.add_run(text)
            set_font(r, size=size, bold=bold)

# ---------------------------------------------------------------------------
doc = Document()

# Поля страницы A4
for section in doc.sections:
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(1.5)
    section.top_margin = Cm(1.5)
    section.bottom_margin = Cm(1.5)

# Стиль по умолчанию
style = doc.styles["Normal"]
style.font.name = FONT
style.font.size = Pt(12)
rPr = style.element.get_or_add_rPr()
rFonts = rPr.find(qn("w:rFonts"))
if rFonts is None:
    rFonts = OxmlElement("w:rFonts")
    rPr.append(rFonts)
for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
    rFonts.set(qn(attr), FONT)

# ---------------------------------------------------------------------------
# Заголовок
add_para(doc, "ПАСПОРТ", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=0)
add_para(doc, "ПРЕДПРИНИМАТЕЛЬСКОГО ПРОЕКТА", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=0)
add_para(doc, "направления «ШАГ В БИЗНЕС»", size=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=0)
add_para(doc, "открытой городской научно-практической конференции", size=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=0)
add_para(doc, "«НАУКА ДЛЯ ЖИЗНИ»", size=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8)

add_para_rich(doc, [("Форма предоставления Паспорта проекта (в формате Word): объём – 2–3 страницы.", False)],
              size=11, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=8)

# ---------------------------------------------------------------------------
# Таблица-паспорт
table = doc.add_table(rows=0, cols=2)
table.style = "Table Grid"
table.alignment = WD_TABLE_ALIGNMENT.CENTER
table.autofit = False
widths = (Cm(5.2), Cm(12.3))

def add_row(label_parts, content_lines, bold_label=True, label_color="D9E2F3"):
    row = table.add_row()
    row.height = Cm(1.2)
    # левая ячейка — название поля
    cell_l = row.cells[0]
    cell_l.width = widths[0]
    shade_cell(cell_l, label_color)
    set_cell_margins(cell_l)
    if isinstance(label_parts, list):
        cell_multiline(cell_l, label_parts, size=11)
    else:
        cell_text(cell_l, label_parts, size=11, bold=bold_label)
    # правая ячейка — содержание
    cell_r = row.cells[1]
    cell_r.width = widths[1]
    set_cell_margins(cell_r)
    cell_multiline(cell_r, content_lines, size=11)
    return row

# 1. Название проекта
add_row("Название проекта", [
    ("«Облачный компьютер» (CloudPC) — платформа, объединяющая слабый ноутбук и мощный компьютер: пользователь работает на своём ноутбуке, а все вычисления выполняются на мощном ПК (или облачном сервере) с автоматической синхронизацией файлов через встроенное облачное хранилище.", False),
])

# 2. Авторы работы
add_row("Авторы работы", [
    "1. Давыдов Владимир Станиславович (докладчик)",
    "2. ФИО соавтора (содокладчика) — при наличии",
    "3. ФИО соавтора (содокладчика) — при наличии",
])

# 3. Руководители работы
add_row("Руководители работы", [
    "1. Татьяна Сергеевна",
    "2. ФИО руководителя — при наличии",
])

# 4. Секция
add_row("Секция", [
    ("Цифровое предпринимательство (платформа, реализуемая посредством сети Интернет). "
     "Возможен выбор секции «Технологическое предпринимательство» — проект сочетает программный продукт "
     "и облачную инфраструктуру.", False),
])

# 5. Название организации
add_row("Название организации", [
    "1. ГБОУ школа № 2127",
    "2. г. Москва, ул. Салтыковская, д. 13Б",
    "3. e-mail: kov6940@gmail.com",
])

# 6. Краткое описание проекта
add_row("Краткое описание проекта (не более 0,5 страницы)", [
    ("1. Цель проекта: разработка и запуск цифровой платформы «Облачный компьютер», которая позволяет "
     "пользователю слабого ноутбука в реальном времени использовать вычислительную мощность своего "
     "стационарного ПК (тариф «Мой ПК») либо арендованных облачных серверов (тариф «Облачный ПК»), а также "
     "хранить файлы в облаке и автоматически синхронизировать их между устройствами.", False),
    ("2. Краткое описание процесса: платформа состоит из трёх компонентов — серверного приложения "
     "(устанавливается на мощный ПК), клиентского приложения (устанавливается на ноутбук) и облачного "
     "хранилища с двусторонней автосинхронизацией. Клиент передаёт ввод пользователя (мышь, клавиатура) "
     "на сервер; сервер выполняет тяжёлые вычисления (рендеринг, монтаж, нейросети, игры) и транслирует "
     "изображение экрана обратно; файлы из рабочей папки ноутбука автоматически синхронизируются с мощным "
     "ПК. Уже разработан и протестирован работающий прототип (MVP) на языке Python и собраны автономные "
     "версии программ для Windows (без установки среды разработки).", False),
    ("3. География сбыта: по всей стране, так как оказание услуг предполагается посредством сети Интернет "
     "(сервис доступен в любом населённом пункте с доступом в Интернет); на старте — Москва и Московская "
     "область с последующим выходом на регионы РФ.", False),
])

# 7. Ценностное предложение
add_row("Ценностное предложение", [
    ("1. Актуальность бизнес-проекта (проблема и её решение): существует разрыв между мобильностью и "
     "производительностью — мощные ноутбуки дорогие, тяжёлые и быстро разряжаются, а лёгкие ультрабуки не "
     "справляются с рендерингом видео, монтажом, локальными нейросетями и современными играми. С ростом "
     "удалённой работы и высокоскоростного интернета (5G, Wi-Fi 6/7) концепция «тонкого клиента» (вся "
     "мощность — на стороне сервера, у пользователя — только экран и клавиатура) становится стандартом. "
     "В России нет ни одного простого локального сервиса, который объединял бы удалённый доступ «в один "
     "клик» без белого IP, встроенную автосинхронизацию рабочих папок и оплату в рублях (СБП).", False),
    ("2. Ценностное предложение: пользователь получает мощность своего домашнего ПК на любом лёгком "
     "ноутбуке из любой точки мира — без покупки второго дорогого ноутбука, без настройки роутера и белого "
     "IP; все файлы автоматически синхронизируются и всегда доступны; данные защищены. Уникальность: "
     "встроенное облачное хранилище с двусторонней автосинхронизацией (этого нет у Parsec, RustDesk, "
     "AnyDesk), работа «в один клик» (Zero-Config) и локальные серверы для РФ с оплатой по СБП.", False),
])

# 8. Целевая аудитория
add_row("Целевая аудитория", [
    ("1. Мобильные креаторы и AI-энтузиасты (приоритет №1) — дизайнеры, специалисты по нейросетям "
     "(ComfyUI, Stable Diffusion, локальные LLM), контент-мейкеры.", False),
    ("2. Видеомонтажёры, 3D-художники и архитекторы (приоритет №1) — Premiere Pro, DaVinci Resolve, "
     "Blender, AutoCAD, Revit.", False),
    ("3. Владельцы MacBook + игровой ПК на Windows (приоритет №2) — игры и Windows-приложения с MacBook.", False),
    ("4. Геймеры-путешественники и студенты со слабыми ноутбуками (приоритет №2).", False),
    ("5. Микро-студии и малый бизнес, B2B (перспективный сегмент) — 3–15 сотрудников, удалённая работа "
     "с сохранением файлов в защищённом контуре студии.", False),
])

# 9. Потребность в инвестициях
add_row("Потребность в инвестициях в проекте, рублей *", [
    ("600 000 рублей — запуск MVP и коммерческой версии: разработка (150 000–300 000 ₽), "
     "инфраструктура на 3–4 месяца (40 000–90 000 ₽), маркетинг и юридическое оформление "
     "(100 000–200 000 ₽).", False),
])

# 10. Источники финансирования
add_row("Предполагаемые источники финансирования, рублей", [
    ("Личные средства (денежные) — 350 000 рублей (сбережения); привлечённые источники — 250 000 рублей "
     "(краудфандинг **, гранты и конкурсы для молодёжных проектов); общая стоимость проекта — 600 000 рублей.", False),
])

# 11. Общая стоимость проекта
add_row("Общая стоимость проекта (всего)", [
    ("Собственные средства — 350 000 рублей (сбережения), привлечённые источники — 250 000 рублей "
     "(краудфандинг / грант), общая стоимость проекта — 600 000 рублей.", False),
])

# 12. Срок реализации
add_row("Срок реализации, лет", [
    ("1 год: разработка и доработка MVP — 3–4 месяца; бета-тест и запуск — 4–6 месяцев; "
     "первые продажи — к концу первого года.", False),
])

# 13. Срок окупаемости
add_row("Срок окупаемости, лет", [
    ("2–3 года (при выходе на 500–1000 активных пользователей и конверсии ~10% в платные тарифы).", False),
])

# 14. Планируемые доходы
add_row("Планируемые доходы", [
    ("1. Тариф «Мой ПК» (подписка): бесплатно — стриминг 1080p 60 FPS, 5 ГБ облачного диска; "
     "Pro — 300–500 ₽/мес (4K 120 FPS, 100 ГБ облака, Wake-on-LAN, несколько мониторов).", False),
    ("2. Тариф «Облачный ПК» (почасовая оплата): 50–90 ₽/час в зависимости от видеокарты, либо пакеты часов.", False),
    ("3. P2P-биржа мощностей: комиссия платформы 15–20% с аренды мощностей пользователей.", False),
    ("Прогноз: при 1000 активных пользователей и конверсии ~10% в платные тарифы выручка — около "
     "40 000–70 000 ₽/мес.", False),
])

# 15. Форма ведения бизнеса
add_row("Планируемая форма ведения бизнеса (индивидуальный предприниматель, самозанятый, малое и среднее предпринимательство)", [
    ("На старте — ИП на УСН (доходы 6%); при масштабировании и запуске собственного дата-центра — "
     "ООО (малое предприятие) в соответствии с ЕГРЮЛ/ЕГРИП.", False),
])

# Сноски
add_para(doc, "", size=6, space_after=2)
add_para(doc, "* Заполняется, если в проекте есть инвестиционная стадия.", size=10, italic=True, space_after=2)
add_para(doc, "** Краудфандинг — практика финансирования проекта или предприятия путём привлечения "
              "небольших сумм денег от большого числа людей, как правило, через Интернет; форма "
              "краудсорсинга и альтернативного финансирования.", size=10, italic=True, space_after=2)

# Ширина колонок
for row in table.rows:
    row.cells[0].width = widths[0]
    row.cells[1].width = widths[1]

out = "Паспорт проекта — Облачный компьютер.docx"
doc.save(out)
print("SAVED", out)
