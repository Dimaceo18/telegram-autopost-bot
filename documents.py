import os, json, sqlite3, re, io
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
BASE=Path(__file__).resolve().parent
BTN='📑 Документы'
PUBLIC='Для пабликов'
BLOG='Для блогеров'
BLOGGERS={'Чтопочем':['https://www.instagram.com/chtopochem_minsk/'],'Куда Минск':['https://www.instagram.com/kudaminsk/'],'Затестил':['https://www.instagram.com/zatestil/']}
SINGLE_BLOGGERS=tuple(BLOGGERS)
BLOGGERS['Все сразу']=[url for urls in BLOGGERS.values() for url in urls]
def blogger_urls(o):
 names=o.get('blogger_names') or [o['blogger']]
 return [url for name in names for url in BLOGGERS[name]]
def blogger_template(kind):
 ext='docx' if kind=='dogovor' else 'xlsx'
 for stem in (kind.capitalize()+'-blogger',kind.capitalize()+' - blogger',kind+' - blogger',kind+'-blogger',kind+'_blogger'):
  path=BASE/f'{stem}.{ext}'
  if path.is_file():return path
 raise ValueError(f'Не найден шаблон {kind.capitalize()}-blogger.{ext}')
def pricing(o):
 if o.get('section')==BLOG:
  from decimal import Decimal
  price=Decimal(o['price']); a=(price/2).quantize(Decimal('0.01')); b=price-a
  return {'название':o['blogger'],'площадки':[{'url':u} for u in blogger_urls(o)]},price,a,b
 t=tariffs(); tariff=t[o['tariff']]; price=tariff[o['mode']]; split=t['разбивка_сумм'][str(price)]; return tariff,price,split['разработка'],split['размещение']
def money_words(price):
 from num2words import num2words
 from decimal import Decimal
 if isinstance(price,Decimal):
  rub=int(price); kop=int((price-rub)*100)
  return num2words(rub,lang='ru')+f' бел. руб. {kop:02d} коп.'
 return num2words(price,lang='ru')+' белорусских рублей'

BACK='↩️ Главное меню'
NEW='➕ Новый контрагент'
UPDATE='🔄 Обновить старые документы'
DELETE='🗑 Удалить контрагента'
DELETE_YES='Да, удалить'
DELETE_NO='Не удалять'
CANCEL='❌ Отмена'
MONTHS='января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
def date_ru(d): return f'{d.day} {MONTHS[d.month-1]} {d.year}'
def tariffs(): return json.loads((BASE/'tariffs.json').read_text(encoding='utf-8'))
def db():
 p=Path(os.getenv('DOCS_DB_PATH',str(BASE/'data'/'documents.sqlite3'))); p.parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(p); c.execute('CREATE TABLE IF NOT EXISTS clients (name TEXT PRIMARY KEY, data TEXT NOT NULL)'); c.execute('CREATE TABLE IF NOT EXISTS orders (number TEXT PRIMARY KEY, data TEXT NOT NULL)'); return c
def replace(p, old, new):
 nodes=p.xpath('.//w:t'); full=''.join(n.text or '' for n in nodes); start=full.find(old)
 if start<0:return
 end=start+len(old); pos=0; inserted=False
 for n in nodes:
  t=n.text or ''; nxt=pos+len(t)
  if pos<end and nxt>start:
   n.text=t[:max(0,start-pos)]+(new if not inserted else '')+t[max(0,end-pos):]; inserted=True
  pos=nxt

def remove_black_fills(wb):
 from openpyxl.styles import PatternFill
 for ws in wb.worksheets:
  for item in list(ws._cells.values()) + list(ws.row_dimensions.values()) + list(ws.column_dimensions.values()):
   fill=item.fill
   if fill.patternType != 'solid': continue
   color=fill.fgColor
   if (color.type == 'rgb' and color.rgb[-6:].upper() == '000000') or (color.type == 'indexed' and color.indexed in (0,8)):
    item.fill=PatternFill(fill_type=None)

def writable_cell(ws, address):
 from openpyxl.cell.cell import MergedCell
 cell=ws[address]
 if isinstance(cell,MergedCell):
  for area in ws.merged_cells.ranges:
   if address in area:
    return ws.cell(area.min_row,area.min_col)
  raise ValueError(f'Не найдена главная ячейка объединения: {address}')
 return cell

def write_values(ws, values):
 targets={}
 for address,value in values.items():
  cell=writable_cell(ws,address)
  if cell.coordinate in targets and targets[cell.coordinate]!=value:
   raise ValueError(f'Конфликт полей шаблона в объединённой ячейке {cell.coordinate}')
  targets[cell.coordinate]=value
 for address,value in targets.items():ws[address].value=value

def set_social_network_total(w, kind, tariff_code):
 networks = {'premium': '"Instagram" , "Вконтакте", "Телеграм".', 'solo_tg': '"Телеграм"'}.get(tariff_code, '"Instagram"')
 writable_cell(w,'C32' if kind == 'schet' else 'A18').value = 'Всего за размещение рекламных объявлений в сообществах соц. cетей: ' + networks

def generate_blogger(c,o):
 from docx import Document
 from openpyxl import load_workbook
 from openpyxl.styles import Alignment
 from copy import copy
 tariff,price,a,b=pricing(o)
 d=datetime.strptime(o['date'],'%d.%m.%Y'); act=datetime.strptime(o['act'],'%d.%m.%Y')
 n=o['number']; sn=o['invoice']; an=o['actnum']; words=money_words(price)
 urls='\n'.join(blogger_urls(o)); placement='Размещение контента в Instagram:\n'+urls
 tax='УНП '+c['unp']+(' ОКПО '+c['okpo'] if c.get('okpo') else '')
 bank='Банк: р/с '+c['iban']+' в '+c['bank']+', БИК: '+c['bic']+('\n'+c['bank_address'] if c.get('bank_address') else '')
 files=[]
 def save(obj,name):
  f=io.BytesIO(); obj.save(f); f.seek(0); f.name=name; files.append(f)
 doc=Document(blogger_template('dogovor'))
 old_intro='Общество с ограниченной ответственностью «Новый Альянс» в лице директора Пашека Игоря Валентиновича, действующего на основании Устава'
 for p in doc.element.xpath('.//w:p'):
  for old,new in [('№431','№'+n),('27 ноября 2026 г.',date_ru(d)+' г.'),(old_intro,c['full']+' в лице '+c['sign_clause'])]:replace(p,old,new)
 table=next(t for t in doc.tables if len(t.rows)==8 and 'Заказчик:' in t.rows[0].cells[5].text)
 def fill_cell(cell,value):
  p=cell.paragraphs[0]
  if p.runs:
   p.runs[0].text=value
   for r in p.runs[1:]:r.text=''
  else:p.add_run(value)
  for extra in cell.paragraphs[1:]:extra._element.getparent().remove(extra._element)
 for row,col,value in [(1,5,c['full']),(2,5,'Юридический адрес: '+c['address']),(3,5,bank),(4,5,tax),(5,5,c['role']),(5,7,c['sign'])]:fill_cell(table.rows[row].cells[col],value)
 save(doc,f'Договор {n}.docx')
 for kind in ('schet','akt'):
  wb=load_workbook(blogger_template(kind)); w=wb.active
  if kind=='schet':
   vals={'F3':f'Счет-фактура №{sn} согласно договору №{n}','F5':date_ru(d)+' г.','D12':c['name'],'D14':c['address'],'C15':bank+'\n'+tax,'C20':'Подготовка, создание фото/видео материала','F20':a,'G20':a,'C21':placement,'F21':b,'G21':b,'F22':price,'G22':price,'C23':'К оплате (без НДС): '+words,'C31':c['role']+': '+c['sign']}; name=f'Счёт {sn} - {n}.xlsx'; rows={'C21':21,'C15':15,'D14':14,'C31':31}
  else:
   vals={'A2':f'Акт выполненных работ (оказанных услуг) №{an}','A4':f'согласно договору №{n}','H5':date_ru(act)+' г.','A7':'ООО «Храмцов Медиа» (именуемый в дальнейшем Исполнитель) и '+c['name']+' (именуемое в дальнейшем Заказчик), составили настоящий акт о том, что Исполнителем были выполнены Заказчику следующие работы (оказаны услуги):','A11':'Подготовка, создание фото/видео материала','E11':a,'F11':a,'A12':placement,'E12':b,'F12':b,'E13':price,'F13':price,'C15':words,'F25':c['name'],'F26':c['address'],'F27':bank,'F31':tax,'F32':c['role'],'I33':c['sign']}; name=f'Акт {an} - {n}.xlsx'; rows={'A12':12,'F26':26,'F27':27,'F32':32,'A7':7}
  write_values(w,vals)
  for address,row in rows.items():
   cell=writable_cell(w,address); align=copy(cell.alignment); align.wrap_text=True; cell.alignment=align
   lines=sum(max(1,(len(line)+34)//35) for line in str(cell.value).splitlines()); w.row_dimensions[row].height=min(400,max(w.row_dimensions[row].height or 15,15*lines))
  remove_black_fills(wb); save(wb,name)
 return files

def generate(c,o):
 if o.get('section')==BLOG:return generate_blogger(c,o)
 from docx import Document
 from openpyxl import load_workbook
 from num2words import num2words
 tariff,price,a,b=pricing(o); assert a+b==price
 d=datetime.strptime(o['date'],'%d.%m.%Y'); act=datetime.strptime(o['act'],'%d.%m.%Y'); n=o['number']; sn=o['invoice']; an=o['actnum']; words=money_words(price); urls='\n'.join(p['url']+(' + Stories' if o['mode']=='цена_пост_stories' and 'instagram' in p['url'] else '') for p in tariff['площадки']); req=f"УНП: {c['unp']}\nР/С: {c['iban']} в {c['bank']}, БИК: {c['bic']}"; intro=f"{c['full']} в лице {c['sign_clause']}"; files=[]
 doc=Document(blogger_template('dogovor') if o.get('section')==BLOG else BASE/'dogovor.docx')
 pairs={'№410':'№'+n,'«30» октября 2026 г.':f'«{d.day}» {MONTHS[d.month-1]} {d.year} г.','Общество с ограниченной ответственностью «Школа Вокала Фа Соль» в лице заместителя директора Запрегаева К.В., действующей на основании доверенности №109 от 16.09.2026г':intro,'31.12.2026':f'31.12.{d.year}','ООО “ШКОЛА ВОКАЛА ФА СОЛЬ”':c['name'],' Адрес: БЕЛАРУСЬ, Г. МИНСК, ул. Кульман 9, ':'Адрес: '+c['address'],'УНП: 193607762 ': 'УНП: '+c['unp'],'Р/С: BY47ALFA30122B37600010270000 в BYN в ЗАО «Альфа-Банк», БИК: ALFABY2X”':req.split('\n')[1],'Запрегаев К.В.':c['sign']}
 for p in doc.element.xpath('.//w:p'):
  for old,new in pairs.items():replace(p,old,new)
 def save(obj,name):
  f=io.BytesIO(); obj.save(f); f.seek(0); f.name=name; files.append(f)
 save(doc,f'Договор {n}.docx')
 for kind in ('schet','akt'):
  wb=load_workbook(blogger_template(kind) if o.get('section')==BLOG else BASE/f'{kind}.xlsx'); w=wb.active
  if kind=='schet':
   vals={'F3':f'Счет-фактура №{sn} согласно договору №{n}','F5':date_ru(d)+' года','D12':c['name'],'D14':c['address'],'C15':req,'C19':'Разработка макета рекламного объявления (текста и фото)','F19':a,'G19':a,'C20':'Размещение рекламных объявлений: '+tariff['название'],'C21':urls,'E21':1,'F21':b,'G21':b,'E33':2,'F33':price,'C34':'К оплате (без НДС): '+words,'C42':c['role']+' '+c['sign']}; name=f'Счёт {sn} - {n}.xlsx'; w.row_dimensions[21].height=min(400,max(w.row_dimensions[21].height or 15,15*len(urls.splitlines())))
  else:
   vals={'A2':f'Акт выполненных работ (оказанных услуг) №{an}','A4':f'согласно счёту-фактуре №{sn} к договору №{n}','H5':date_ru(act)+' г.','A7':'Общество с ограниченной ответственностью «Храмцов Медиа» в лице директора Храмцова Павла Александровича, именуемое в дальнейшем «Исполнитель», и '+intro+', именуемое в дальнейшем «Заказчик», составили настоящий Акт о том, что Исполнителем были выполнены Заказчику следующие работы (оказаны услуги):','A10':'Создание рекламного материала (текст и изображение)','C10':a,'F10':a,'I10':a,'A11':'Размещение рекламных материалов: '+tariff['название']+'\n'+urls,'C11':b,'F11':b,'I11':b,'I18':b,'F19':price,'I19':price,'C21':words,'F32':c['name'],'F33':c['address'],'F34':req,'F38':c['role'],'H38':c['sign']}; name=f'Акт {an} - {n}.xlsx'; w.row_dimensions[11].height=min(400,max(w.row_dimensions[11].height or 15,15*(len(urls.splitlines())+1)))
  if o.get('section')==BLOG:
   vals['C19' if kind=='schet' else 'A10']='Создание рекламного материала'
  write_values(w,vals)
  set_social_network_total(w,kind,o.get('tariff','blogger'))
  remove_black_fills(wb)
  save(wb,name)
 return files

def old_workbook(data):
 from openpyxl import load_workbook
 wb=load_workbook(io.BytesIO(data)); w=wb.active
 for kind,head,ref,client in [('schet','F3','F3','D12'),('akt','A2','A4','F32')]:
  title=str(w[head].value or ''); reference=str(w[ref].value or '')
  if not re.search('сч[её]т-фактур' if kind=='schet' else 'акт выполненных',title,re.I):continue
  n=re.search(r'договору\s*№\s*(\d+)',reference,re.I)
  if not n or not w[client].value:raise ValueError('Не найден номер договора или заказчик в файле.')
  return kind,n.group(1),str(w[client].value)
 raise ValueError('Не распознан шаблон счёта или акта. Пришлите Excel-файл вашего обычного формата.')

def update_workbook(data,kind,s):
 from openpyxl import load_workbook
 from num2words import num2words
 wb=load_workbook(io.BytesIO(data));w=wb.active
 t=tariffs();tariff=t[s['tariff']];price=tariff[s['mode']];split=t['разбивка_сумм'][str(price)];a,b=split['разработка'],split['размещение'];assert a+b==price
 urls='\n'.join(p['url']+(' + Stories' if s['mode']=='цена_пост_stories' and 'instagram' in p['url'] else '') for p in tariff['площадки']);words=num2words(price,lang='ru')+' белорусских рублей';n=s['number'];sn=s['invoice'];an=s.get('actnum','01')
 if kind=='schet':
  vals={'F3':f'Счет-фактура №{sn} согласно договору №{n}','F5':date_ru(datetime.strptime(s['date'],'%d.%m.%Y'))+' года','C20':'Размещение рекламных объявлений: '+tariff['название'],'C21':urls,'E19':1,'F19':a,'G19':a,'E21':1,'F21':b,'G21':b,'E33':2,'F33':price,'C34':'К оплате (без НДС): '+words}
  rows=range(22,32);cols='CDEFG';r=21;name=f'Счёт {sn} - {n}.xlsx'
 else:
  vals={'A2':f'Акт выполненных работ (оказанных услуг) №{an}','A4':f'согласно счёту-фактуре №{sn} к договору №{n}','H5':date_ru(datetime.strptime(s['act'],'%d.%m.%Y'))+' г.','A11':'Размещение рекламных материалов: '+tariff['название']+'\n'+urls,'C10':a,'D10':1,'F10':a,'I10':a,'C11':b,'D11':1,'F11':b,'I11':b,'I18':b,'F19':price,'I19':price,'C21':words}
  rows=range(12,18);cols='ACDEFGHI';r=11;name=f'Акт {an} - {n}.xlsx'
 from openpyxl.cell.cell import MergedCell
 for row in rows:
  for col in cols:
   cell=w[f'{col}{row}']
   if not isinstance(cell,MergedCell):cell.value=None
 write_values(w,vals)
 w.row_dimensions[r].height=min(400,max(w.row_dimensions[r].height or 15,15*(len(urls.splitlines())+1)))
 set_social_network_total(w,kind,s['tariff'])
 remove_black_fills(wb);f=io.BytesIO();wb.save(f);f.seek(0);f.name=name;return f

FIELDS={'name':'Краткое название','full':'Полное юридическое название','address':'Юридический адрес','unp':'УНП','iban':'Расчётный счёт','bank':'Банк','bic':'БИК','role':'Должность подписанта (именительный падеж)','sign':'Фамилия И.О. подписанта','sign_clause':'Фраза после «в лице» (например: директора Иванова И.И., действующего на основании Устава)'}
def parse_requisites(text):
 c={}; addresses=[]
 for key,pattern in {'unp':r'(?:УНП|УНН)\s*[:№]?\s*(\d{9})(?!\d)','okpo':r'ОКПО\s*[:№]?\s*(\d{8,12})(?!\d)','iban':r'(?<![A-Z0-9])(BY(?:[ \t]*[A-Z0-9]){26})(?![A-Z0-9])','bic':r'(?:БИК|BIC|SWIFT)\s*[:№]?\s*([A-Z0-9]{8})(?![A-Z0-9])'}.items():
  m=re.search(pattern,text,re.I)
  if m:c[key]=re.sub(r'\s+','',m.group(1)).upper()
 for raw in text.splitlines():
  line=raw.strip(' #*\t'); low=line.lower()
  if not line:continue
  if re.match(r'^(?:юр(?:идический)?[. ]*адрес|адрес банка|адрес)\s*:',line,re.I) or re.match(r'^\d{6}\b',line) or re.match(r'^(?:г\.\s*|город\s+|республика беларусь)',line,re.I):
   val=re.sub(r'^(?:юр(?:идический)?[. ]*адрес|адрес банка|адрес)\s*:\s*','',line,flags=re.I)
   if low.startswith('адрес банка'):c['bank_address']=val
   elif low.startswith('юр'):c['address']=val
   else:addresses.append(val)
   continue
  if re.search(r'банк|приорбанк|^цбу\b',line,re.I) and not re.search(r'^(?:БИК|BIC|SWIFT|Р/с|IBAN)',line,re.I):
   c.setdefault('bank',re.sub(r'^банк\s*:\s*','',line,flags=re.I));continue
  if re.search(r'^(?:УНП|УНН|ОКПО|Р/с|IBAN|БИК|BIC|SWIFT|BY[0-9])',line,re.I):continue
  if re.match(r'^(?:ООО|ОАО|ЗАО|ИП|УП|ЧУП|ОДО|Общество с|Индивидуальный предприниматель)\b',line,re.I):
   c.setdefault('full',line);c.setdefault('name',line);continue
  if re.search(r'директор|подписант|доверенност|устав',line,re.I):continue
  c.setdefault('name',line)
 if addresses:
  if 'address' not in c:c['address']=addresses.pop(0)
  if addresses:c.setdefault('bank_address',addresses[0])
 return c

def valid_field(key,value):
 value=value.strip()
 if key in ('iban','bic'):value=re.sub(r'\s+','',value).upper()
 patterns={'unp':r'\d{9}','iban':r'BY[A-Z0-9]{26}','bic':r'[A-Z0-9]{8}'}
 if not value or (key in patterns and not re.fullmatch(patterns[key],value)):raise ValueError('Неверный формат. '+FIELDS[key]+': '+{'unp':'9 цифр, например 193412960','iban':'BY и 26 букв/цифр (28 символов всего)','bic':'8 латинских букв/цифр, например PJCBBY2X'}.get(key,'непустой текст')+'. Введите ещё раз.')
 return value

def install(bot, main_menu, clear_state):
 from telebot.types import ReplyKeyboardMarkup, KeyboardButton
 states={}
 def allowed(m):return m.chat.type=='private' and str(m.from_user.id) in re.split(r'[,;\s]+',os.getenv('DOCS_ADMIN_IDS',''))
 def say(m,t,buttons=()):
  kb=ReplyKeyboardMarkup(resize_keyboard=True); [kb.row(KeyboardButton(x)) for x in buttons]; kb.row(KeyboardButton(BACK)); bot.send_message(m.chat.id,t,reply_markup=kb)
 def choose(m,s):
  with db() as con: names=[r[0] for r in con.execute('SELECT name FROM clients ORDER BY name')]
  s['step']='client'; say(m,'Выберите контрагента:',[NEW]+([UPDATE] if s.get('section')!=BLOG else [])+([DELETE] if names else [])+names)
 def pick_tariff(m,s):
  if s.get('section')==BLOG:
   s['step']='blogger';say(m,'Выберите блогера или количество:',list(SINGLE_BLOGGERS)+['Два блогера','Все сразу']);return
  s['step']='tariff'; say(m,'Выберите тариф:',[v['название'] for k,v in tariffs().items() if k!='разбивка_сумм'])
 def next_field(m,s):
  c=s['client']
  for k in FIELDS:
   if c.get(k):
    try:c[k]=valid_field(k,c[k])
    except ValueError as e:
     s['step']='missing';s['field']=k;say(m,str(e));return
  missing=next((k for k in FIELDS if not c.get(k)),None)
  if missing:
   s['step']='missing';s['field']=missing;say(m,'Укажите: '+FIELDS[missing]);return
  s['step']='save';say(m,'Проверьте реквизиты:\n'+'\n'.join(FIELDS.get(k,{'okpo':'ОКПО','bank_address':'Адрес банка'}.get(k,k))+': '+v for k,v in c.items()),['Сохранить','Исправить'])
 @bot.message_handler(content_types=['document'],func=lambda m: allowed(m) and (m.from_user.id in states) and states[m.from_user.id].get('step')=='upload_old')
 def upload_old(m):
  s=states[m.from_user.id]
  try:
   if not (m.document.file_name or '').lower().endswith('.xlsx'):raise ValueError('Пришлите файл .xlsx.')
   if (m.document.file_size or 0)>10*1024*1024:raise ValueError('Файл должен быть не больше 10 МБ.')
   data=bot.download_file(bot.get_file(m.document.file_id).file_path);kind,n,client=old_workbook(data)
   if s.get('old_files') and (s['number']!=n or s['old_client'].casefold()!=client.casefold()):raise ValueError('Номер договора или заказчик не совпадает с первым файлом.')
   s.setdefault('old_files',{})[kind]=data;s['number']=n;s['old_client']=client
   say(m,f'Получен {"счёт" if kind=="schet" else "акт"}. Заказчик: {client}, договор №{n}. Пришлите второй файл или нажмите «Продолжить».',['Продолжить'])
  except Exception as e:say(m,'Не удалось принять файл: '+str(e),['Продолжить'] if s.get('old_files') else [])
 def match(m):return m.text in (BTN,'/documents') or (m.from_user.id in states and allowed(m) and not getattr(m,'forward_origin',None) and not getattr(m,'forward_from_chat',None))
 @bot.message_handler(content_types=['text'],func=match)
 def handle(m):
  uid=m.from_user.id; text=m.text.strip()
  if not allowed(m):bot.send_message(m.chat.id,'Доступ к документам закрыт.');return
  if text in (BACK,CANCEL,'/cancel','/start','/help','/stop'):
   states.pop(uid,None); clear_state(uid); bot.send_message(m.chat.id,'Главное меню',reply_markup=main_menu());return
  if text in (BTN,'/documents'):
   clear_state(uid); states[uid]={'step':'section'}; say(m,'Выберите направление:',[PUBLIC,BLOG]);return
  s=states[uid]; step=s['step']
  try:
   if step=='section':
    if text not in (PUBLIC,BLOG):raise ValueError('Выберите направление.')
    s['section']=text;choose(m,s)
   elif step=='blogger':
    if text=='Два блогера':
     s['step']='blogger_first';say(m,'Выберите первого блогера:',SINGLE_BLOGGERS);return
    if text not in BLOGGERS:raise ValueError('Выберите блогера из списка.')
    s.pop('blogger_names',None)
    s['blogger']=text;s['step']='blog_price';say(m,'Введите общую стоимость услуг в BYN, например 850 или 850,50.')
   elif step=='blogger_first':
    if text not in SINGLE_BLOGGERS:raise ValueError('Выберите первого блогера из списка.')
    s['blogger_names']=[text];s['step']='blogger_second';say(m,'Выберите второго блогера:',[x for x in SINGLE_BLOGGERS if x!=text])
   elif step=='blogger_second':
    if text not in SINGLE_BLOGGERS or text in s['blogger_names']:raise ValueError('Выберите другого блогера из списка.')
    s['blogger_names'].append(text);s['blogger']=' + '.join(s['blogger_names']);s['step']='blog_price';say(m,'Введите общую стоимость услуг в BYN, например 850 или 850,50.')
   elif step=='blog_price':
    from decimal import Decimal
    if not re.fullmatch(r'\d{1,8}(?:[.,]\d{1,2})?',text) or Decimal(text.replace(',','.'))<=0:raise ValueError('Введите положительную сумму в BYN, до двух знаков после запятой.')
    s['price']=str(Decimal(text.replace(',','.')).quantize(Decimal('0.01')));s['mode']='blogger';s['step']='number';say(m,'Введите номер договора')
   elif step=='upload_old':
    if text!='Продолжить' or not s.get('old_files'):raise ValueError('Пришлите Excel-файл или нажмите «Продолжить» после загрузки.')
    pick_tariff(m,s)
   elif step=='old_date':
    try:
     if text=='Сегодня':d=datetime.now(ZoneInfo('Europe/Minsk'))
     elif text=='Следующий день' and s.get('date'):d=datetime.strptime(s['date'],'%d.%m.%Y')+timedelta(days=1)
     else:
      if not re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}',text):raise ValueError()
      d=datetime.strptime(text,'%d.%m.%Y')
    except ValueError:raise ValueError('Введите дату в формате ДД.ММ.ГГГГ, например 06.12.2026.')
    key=s['old_date_key'];s[key]=d.strftime('%d.%m.%Y')
    if key=='date' and 'akt' in s['old_files']:
     s['old_date_key']='act';say(m,'Дата акта:',['Сегодня','Следующий день']);return
    s['step']='old_invoice';say(m,'Новый номер счёта:',['01'])
   elif step in ('old_invoice','old_actnum'):
    if not re.fullmatch(r'[0-9]{1,12}',text) or int(text)==0:raise ValueError('Введите номер цифрами, например 02.')
    s['invoice' if step=='old_invoice' else 'actnum']=text
    if step=='old_invoice' and 'akt' in s['old_files']:
     s['step']='old_actnum';say(m,'Новый номер акта:',['01']);return
    s['step']='old_confirm';say(m,f"{s['old_client']}\nДоговор №{s['number']}\n{tariffs()[s['tariff']]['название']} — {tariffs()[s['tariff']][s['mode']]} BYN\nСчёт №{s['invoice']} {s.get('date','')}\nАкт №{s.get('actnum','—')} {s.get('act','')}",['Обновить файлы'])
   elif step=='old_confirm':
    if text!='Обновить файлы':raise ValueError('Нажмите «Обновить файлы».')
    files=[update_workbook(data,kind,s) for kind,data in s['old_files'].items()]
    for f in files:bot.send_document(m.chat.id,f)
    states.pop(uid,None);clear_state(uid);bot.send_message(m.chat.id,'Документы обновлены.',reply_markup=main_menu())
   elif step=='delete_client':
    if text==DELETE_NO:
     choose(m,s);return
    with db() as con:r=con.execute('SELECT name FROM clients WHERE name=?',(text,)).fetchone()
    if not r:raise ValueError('Выберите контрагента из списка для удаления')
    s['delete_name']=r[0];s['step']='delete_confirm';say(m,f'Удалить контрагента «{r[0]}» из базы? История заказов сохранится.',[DELETE_YES,DELETE_NO]);return
   elif step=='delete_confirm':
    if text==DELETE_NO:
     s.pop('delete_name',None);choose(m,s);return
    if text!=DELETE_YES:raise ValueError('Подтвердите удаление или выберите «Не удалять»')
    name=s.pop('delete_name')
    with db() as con: deleted=con.execute('DELETE FROM clients WHERE name=?',(name,)).rowcount
    bot.send_message(m.chat.id,f'Контрагент «{name}» удалён.' if deleted else 'Контрагент уже отсутствует в базе.')
    choose(m,s);return
   elif step=='client':
    if text==UPDATE:
     if s.get('section')==BLOG:raise ValueError('Обновление старых файлов доступно в разделе для пабликов.')
     s.clear();s['step']='upload_old';say(m,'Пришлите старый счёт или акт в формате .xlsx. Можно оба файла по очереди.');return
    if text==DELETE:
     with db() as con:names=[r[0] for r in con.execute('SELECT name FROM clients ORDER BY name')]
     if not names:
      bot.send_message(m.chat.id,'В базе нет контрагентов.');choose(m,s);return
     s['step']='delete_client';say(m,'Выберите контрагента для удаления:',names+[DELETE_NO]);return
    if text==NEW:
     s['step']='new'; say(m,'Пришлите реквизиты одним сообщением в свободном формате.');return
    with db() as con:r=con.execute('SELECT data FROM clients WHERE name=?',(text,)).fetchone()
    if not r:raise ValueError('Выберите клиента из списка')
    s['client']=json.loads(r[0]);next_field(m,s)
   elif step=='new':
    c=parse_requisites(text)
    if not c:raise ValueError('Не удалось распознать реквизиты')
    s['client']=c;next_field(m,s)
   elif step=='missing':
    key=s['field'];s['client'][key]=valid_field(key,text);next_field(m,s)
   elif step=='save':
    if text=='Исправить':s['step']='new';say(m,'Пришлите исправленные реквизиты одним сообщением');return
    if text!='Сохранить':raise ValueError('Подтвердите сохранение')
    c=s['client'];
    with db() as con:con.execute('INSERT OR REPLACE INTO clients VALUES (?,?)',(c['name'],json.dumps(c,ensure_ascii=False)))
    pick_tariff(m,s)
   elif step=='tariff':
    t=tariffs(); code=next((k for k,v in t.items() if k!='разбивка_сумм' and v['название']==text),None)
    if not code:raise ValueError('Выберите тариф')
    s['tariff']=code;s['step']='mode';say(m,'Формат размещения:',[f'Пост — {t[code]["цена_пост"]} BYN']+([f'Пост + Stories — {t[code]["цена_пост_stories"]} BYN'] if t[code]['цена_пост_stories'] else []))
   elif step=='mode':
    t=tariffs()[s['tariff']]; opts={f'Пост — {t["цена_пост"]} BYN':'цена_пост'}
    if t['цена_пост_stories']:opts[f'Пост + Stories — {t["цена_пост_stories"]} BYN']='цена_пост_stories'
    if text not in opts:raise ValueError('Выберите формат')
    s['mode']=opts[text]
    if s.get('old_files'):
     s['step']='old_date';s['old_date_key']='date' if 'schet' in s['old_files'] else 'act';say(m,'Новая дата счёта:' if s['old_date_key']=='date' else 'Новая дата акта:',['Сегодня']);return
    s['step']='number';say(m,'Введите номер договора')
   elif step=='duplicate':
    if text=='Другой номер':
     s.pop('replace_order',None);s['step']='number';say(m,'Введите другой номер договора, например 411');return
    if text!='Обновить документы':raise ValueError('Выберите «Обновить документы» или «Другой номер».')
    s['replace_order']=True;s['step']='date';say(m,'Дата договора (ДД.ММ.ГГГГ):',['Сегодня'])
   elif step in ('number','invoice','actnum'):
    if not re.fullmatch(r'[0-9]{1,12}',text) or int(text)==0:raise ValueError('Введите номер цифрами, от 1 до 12 цифр, например 411 или 01. Повторите ввод.')
    s[step]=text
    if step=='number':
     s.pop('replace_order',None)
     with db() as con: existing=con.execute('SELECT data FROM orders WHERE number=?',(text,)).fetchone()
     if existing:
      old=json.loads(existing[0]);old_name=old.get('client',{}).get('name','неизвестен');s['step']='duplicate';say(m,f'Договор №{text} уже есть в базе. Контрагент: {old_name}. Обновить запись или выбрать другой номер?',['Обновить документы','Другой номер']);return
     s['step']='date';say(m,'Дата договора (ДД.ММ.ГГГГ):',['Сегодня'])
    elif step=='invoice':s['step']='actnum';say(m,'Номер акта:',['01'])
    else:
     s['step']='confirm';t,price,a,b=pricing(s);say(m,f"{s['client']['name']}\n{t['название']} — {price} BYN\nСоздание: {a} BYN; размещение: {b} BYN\nДоговор №{s['number']} от {s['date']}\nСчёт №{s['invoice']} от {s['date']}\nАкт №{s['actnum']} от {s['act']}",['Создать документы'])
   elif step in ('date','act'):
    if text=='Сегодня' and step=='date':d=datetime.now(ZoneInfo('Europe/Minsk'))
    elif text=='Следующий день' and step=='act':d=datetime.strptime(s['date'],'%d.%m.%Y')+timedelta(days=1)
    else:
     try:
      if not re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}',text):raise ValueError()
      d=datetime.strptime(text,'%d.%m.%Y')
     except ValueError:
      say(m,'Неверная дата. Введите существующую дату в формате ДД.ММ.ГГГГ, например 06.12.2026.', ['Сегодня'] if step=='date' else ['Следующий день']);return
    if step=='act' and d<datetime.strptime(s['date'],'%d.%m.%Y'):raise ValueError('Дата акта не может быть раньше договора. Введите дату повторно в формате ДД.ММ.ГГГГ или выберите «Следующий день».')
    s[step]=d.strftime('%d.%m.%Y')
    if step=='date':s['step']='act';say(m,'Дата акта:',['Следующий день'])
    else:s['step']='invoice';say(m,'Номер счёта:',['01'])
   elif step=='confirm':
    if text!='Создать документы':raise ValueError('Подтвердите создание')
    files=generate(s['client'],s)
    try:
     with db() as con:
      payload=(s['number'],json.dumps(s,ensure_ascii=False))
      if s.get('replace_order'):
       con.execute('INSERT INTO orders VALUES (?,?) ON CONFLICT(number) DO UPDATE SET data=excluded.data',payload)
      else:con.execute('INSERT INTO orders VALUES (?,?)',payload)
    except sqlite3.IntegrityError:
     s['step']='number';say(m,'Этот номер уже появился в базе. Введите номер повторно для выбора обновления или другого номера.');return
    states.pop(uid,None);clear_state(uid)
    for f in files:bot.send_document(m.chat.id,f)
    bot.send_message(m.chat.id,'Документы готовы.',reply_markup=main_menu())
  except ValueError as e:
   if step=='confirm':bot.send_message(m.chat.id,'Не удалось создать документы: '+str(e))
   else:bot.send_message(m.chat.id,str(e)+'\nПовторите ввод.')
  except Exception as e:bot.send_message(m.chat.id,'Не удалось выполнить действие: '+str(e))
