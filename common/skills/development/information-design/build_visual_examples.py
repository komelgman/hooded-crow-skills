"""Build synthetic, editable SVG few-shots; repository development tool only."""
from pathlib import Path
from html import escape
import argparse

ROOT = Path(__file__).resolve().parents[4]
INK = '#19384b'
MUTED = '#486374'
PALETTE = {'control':'#286da3','data':'#087b6c','model':'#9b6b22','monitor':'#7356aa','neutral':'#4c7184'}
FILLS = {'control':'#f1f6fc','data':'#f0f7f4','model':'#fcf7ee','monitor':'#f6f3fb','neutral':'#f2f6f7'}

class Drawing:
    def __init__(self, height, category, title, subtitle, description):
        self.h=height
        self.parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="{height}" viewBox="0 0 1280 {height}" role="img" aria-labelledby="title desc" font-family="Arial, Helvetica, sans-serif">',f'<title id="title">{escape(title)}</title>',f'<desc id="desc">{escape(description)}</desc>','<rect width="1280" height="100%" fill="white"/>','<defs>']
        for k,c in PALETTE.items():
            self.parts.append(f'<marker id="arrow-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="{c}"/></marker>')
        self.parts.append('<marker id="open-monitor" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M1 1 L9 5 L1 9" fill="none" stroke="#7356aa" stroke-width="1.5"/></marker></defs>')
        self.text(40,38,category.upper(),14,PALETTE['data'],700)
        self.text(40,82,title,32,INK,700)
        self.text(40,112,subtitle,16,MUTED)
    def text(self,x,y,value,size=15,color=MUTED,weight=400,anchor='start',halo=False):
        extra=' paint-order="stroke" stroke="white" stroke-width="6" stroke-linejoin="round"' if halo else ''
        self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"{extra}>{escape(str(value))}</text>')
    def rect(self,x,y,w,h,fill='white',stroke='#a3bac4',r=8,dash=None):
        extra=f' stroke-dasharray="{dash}"' if dash else ''
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="1.3"{extra}/>')
    def lane(self,y,h,title,kind='neutral'):
        self.rect(32,y,1216,h,FILLS[kind],'#d7e3e7',14)
        self.text(52,y+28,title,16,PALETTE[kind],700)
    def card(self,x,y,w,h,title,lines=(),kind=None):
        self.rect(x,y,w,h)
        if kind:
            col=PALETTE[kind]
            self.parts.append(f'<line x1="{x+15}" y1="{y+2}" x2="{x+90}" y2="{y+2}" stroke="{col}" stroke-width="3"/>')
        titles=title if isinstance(title,list) else [title]
        for i,line in enumerate(titles): self.text(x+15,y+27+i*22,line,18,INK,700)
        for i,line in enumerate(lines): self.text(x+15,y+28+len(titles)*22+i*21,line,15)
    def edge(self,points,label=None,at=None,kind='neutral',dash=False,open_head=False):
        d=' '.join(f'{x},{y}' for x,y in points)
        style=' stroke-dasharray="6 4"' if dash else ''
        marker='open-monitor' if open_head else f'arrow-{kind}'
        self.parts.append(f'<polyline points="{d}" fill="none" stroke="{PALETTE[kind]}" stroke-width="1.9" stroke-linejoin="round" marker-end="url(#{marker})"{style}/>')
        if label:self.text(*at,label,14,PALETTE[kind],anchor='middle',halo=True)
    def note(self,x,y,w,h,title,lines,kind='neutral'):
        self.rect(x,y,w,h,'white','#c4d5dc',8,'5 4')
        self.text(x+14,y+23,title,15,PALETTE[kind],700)
        for i,l in enumerate(lines):self.text(x+14,y+46+i*19,l,14)
    def legend(self,y,items):
        for x,kind,label in items:
            self.edge([(x,y-5),(x+31,y-5)],kind=kind,dash=kind=='monitor')
            self.text(x+42,y,label,14,PALETTE[kind])
    def save(self,p):
        p.write_text('\n'.join(self.parts+['</svg>'])+'\n',encoding='utf-8')


def architecture():
    d=Drawing(840,'Архитектурный обзор · синтетический пример','Сервисы и контуры ответственности','Слои группируют ответственность; стрелки показывают конкретные обращения и передаваемые артефакты.','Сверху канал запроса и управление, в середине сервисы данных и модели, снизу подготовка и наблюдаемость. Оркестратор обращается к трём сервисам; загрузчик публикует индекс и снимок. Телеметрия идёт в отдельный контур.')
    d.lane(146,174,'КАНАЛ И УПРАВЛЕНИЕ')
    d.lane(374,174,'ДАННЫЕ И МОДЕЛЬ')
    d.lane(604,162,'ПОДГОТОВКА И НАБЛЮДАЕМОСТЬ')
    d.card(56,207,220,86,'Интерфейс',['Запрос и показ ответа'])
    d.card(376,207,235,86,'API',['Идентификация','Маршрутизация'])
    d.card(810,207,376,86,'Оркестратор',['План запроса · выбор источников','Сборка и проверка ответа'])
    d.edge([(276,250),(376,250)],'запрос',(326,237),kind='control')
    d.edge([(611,250),(810,250)],'вызов',(710,237),kind='control')
    # One origin, shared routing corridor; branches are calls to independent targets.
    d.parts.append('<path d="M998 293 V350 H286 M998 350 H1036" fill="none" stroke="#286da3" stroke-width="1.9"/>')
    for x,label in [(286,'поиск'),(585,'версия данных'),(1036,'генерация')]:
        d.edge([(x,350),(x,432)],label,(x,418),kind='control')
    d.card(56,432,260,90,'Search API',['Индекс документов','Поиск с фильтрами'])
    d.card(440,432,290,90,'Snapshot Store',['Версии и содержимое','Опубликованные снимки'])
    d.card(886,432,300,90,'Model Runtime',['Генерация по контексту','Отдельный вычислительный сервис'])
    d.card(56,661,260,82,'Загрузчик',['Проверка и подготовка данных'])
    d.card(440,661,290,82,'Снимок vN',['Согласованная версия корпуса'])
    d.card(886,661,300,82,'Наблюдаемость',['События · метрики · трассы'])
    d.edge([(316,681),(410,681),(410,570),(186,570),(186,522)],'индекс',(285,558),kind='data')
    d.edge([(316,702),(440,702)],'снимок',(378,724),kind='data')
    d.edge([(585,661),(585,522)],'публикация',(585,586),kind='data')
    d.edge([(1186,250),(1226,250),(1226,578),(1100,578),(1100,661)],'телеметрия',(1090,566),kind='monitor',dash=True)
    d.legend(803,[(56,'control','Вызов'),(300,'data','Публикация данных'),(640,'monitor','Наблюдение')])
    return d


def detail():
    d=Drawing(835,'Раскрытие одного сервиса · синтетический пример','Оркестратор: от запроса к ответу','Тот же сервис из обзора раскрыт до функций; внешние зависимости сохраняют имена и остаются свёрнутыми.','Вход вызывает run_query, затем prepare_context. Рабочий путь состоит из retrieve, compose и verify. Эти функции обращаются соответственно к Search API, Model Runtime и Snapshot Store. Полосы обозначают смысловые группы, а не физическое время.')
    d.lane(146,166,'ВХОД В ОРКЕСТРАТОР')
    d.lane(365,176,'ОПЕРАЦИИ НАД ЗАПРОСОМ')
    d.lane(601,163,'ВНЕШНИЕ СЕРВИСЫ')
    for x,title,lines in [(56,'API · свёрнут',['Передаёт проверенный запрос']),(480,'run_query',['Создаёт состояние запроса']),(904,'prepare_context',['Права · параметры · версия'])]:
        d.card(x,205,280,82,title,lines)
    d.edge([(336,246),(480,246)],'вызов',(408,234),kind='control')
    d.edge([(760,246),(904,246)],'состояние',(832,234),kind='control')
    d.edge([(1044,287),(1044,339),(320,339),(320,427)],'подготовленный контекст',(680,328),kind='control')
    for x,title,lines in [(56,'retrieve',['Отбирает доступные данные']),(480,'compose',['Формирует проект ответа']),(904,'verify',['Проверяет и возвращает ответ'])]:
        d.card(x,427,280,88,title,lines)
    d.edge([(336,471),(480,471)],'данные',(408,459),kind='control')
    d.edge([(760,471),(904,471)],'проект ответа',(832,459),kind='control')
    for x,title,lines,label in [(56,'Search API',['Поиск по текущей версии'],'search(query)'),(480,'Model Runtime',['Генерация из контекста'],'generate(context)'),(904,'Snapshot Store',['Сверка с исходными данными'],'verify_refs(answer)')]:
        d.card(x,657,280,82,title,lines)
        port=x+(214 if x==56 else 140)
        d.edge([(port,515),(port,657)],label,(port,581),kind='neutral')
    d.text(40,808,'Горизонталь: рабочий путь. Вертикаль: переход к зависимости. Время и длительности здесь не закодированы.',15)
    return d


def lifecycle():
    d=Drawing(968,'Жизненный цикл данных · синтетический пример','Подготовка → обучение → применение','Разные режимы работы соединяются именованными артефактами: историей признаков, моделью и онлайн-признаками.','В подготовке исходные события проходят проверку и попадают в хранилище признаков. Исторические признаки используются для обучения, актуальные — для онлайн-прогноза. Обучение публикует модель с версией. Прогноз использует совместимые версии модели и признаков.')
    d.lane(146,254,'01 · ПОДГОТОВКА ДАННЫХ',kind='neutral')
    d.lane(461,164,'02 · ОБУЧЕНИЕ',kind='model')
    d.lane(723,160,'03 · ОНЛАЙН-ПРИМЕНЕНИЕ',kind='control')
    d.card(56,210,220,90,'События',['Синтетические наблюдения','Время · объект · значение'])
    d.card(350,210,260,90,'Проверка и расчёт',['Полнота · дубли · схема','Единое определение признаков'])
    d.card(738,202,440,144,'Хранилище признаков',[])
    d.parts.append('<line x1="958" y1="249" x2="958" y2="328" stroke="#d5e4df"/>')
    d.text(758,271,'История · offline',16,PALETTE['data'],700)
    d.text(758,298,'Состояние на момент t',15)
    d.text(980,271,'Текущие · online',16,PALETTE['data'],700)
    d.text(980,298,'Версия признаков vN',15)
    d.edge([(276,255),(350,255)],'данные',(313,242),kind='neutral')
    d.edge([(610,255),(738,255)],'признаки',(674,242),kind='data')
    d.text(56,342,'Правило согласованности',15,PALETTE['data'],700)
    d.text(56,368,'Модель публикуется вместе с совместимой версией признаков.',15)
    d.edge([(846,346),(846,430),(235,430),(235,521)],'история признаков',(502,418),kind='data')
    for x,w,title,lines in [(56,250,'Выборка на момент t',['Исторические значения','Без сведений из будущего']),(414,260,'Обучение',['Выборка → параметры модели','Проверка на отложенных данных']),(878,300,'Модель vN',['Параметры + версия признаков','Публикация после проверки'])]:
        d.card(x,521,w,90,title,lines)
    d.edge([(306,566),(414,566)],'выборка',(360,554),kind='model')
    d.edge([(674,566),(878,566)],'модель + версия',(776,554),kind='model')
    d.edge([(1028,611),(1028,660),(505,660),(505,781)],'модель vN',(813,648),kind='model')
    d.edge([(1178,305),(1220,305),(1220,693),(695,693),(695,781)],'текущие признаки vN',(1000,681),kind='data')
    d.card(56,781,240,82,'Онлайн-запрос',['Объект и текущий контекст'])
    d.card(423,781,350,82,'Сервис прогноза',['Модель + совместимые признаки'])
    d.card(940,781,238,82,'Прогноз',['Результат и версия модели'])
    d.edge([(296,822),(423,822)],'запрос',(359,810),kind='control')
    d.edge([(773,822),(940,822)],'результат',(857,810),kind='control')
    d.legend(927,[(56,'neutral','Исходные данные'),(350,'data','Признаки'),(620,'model','Модель'),(880,'control','Онлайн-запрос / ответ')])
    return d


def responsibilities():
    d=Drawing(1090,'Поток и ответственность · синтетический пример','Кто принимает, исполняет и масштабирует','Кэш отвечает сразу; промах создаёт задание. Исполнение и наблюдение имеют разные обязанности и связи.','Запрос проходит через API и кэш. Промах поступает через допуск в хранилище заданий и очередь. Worker получает задание и контекст, вызывает Runtime и сохраняет результат. Метрики очереди управляют общей группой Worker и Runtime. API и кэш в эту группу не входят.')
    d.lane(146,172,'01 · API И КЭШ — принять запрос и выбрать путь',kind='control')
    d.lane(375,165,'02 · ПРИЁМ ЗАДАНИЙ — надёжно зафиксировать и передать',kind='model')
    d.lane(602,213,'03 · ИСПОЛНЕНИЕ',kind='data')
    d.lane(869,156,'04 · НАБЛЮДЕНИЕ И УПРАВЛЕНИЕ МОЩНОСТЬЮ',kind='monitor')
    for x,w,title,lines in [(56,235,'Клиент',['Запрос · получение результата']),(405,250,'API',['Права · request_id','Ответ или job_id']),(950,244,'Cache Router',['Hit → готовый ответ','Miss → новое задание'])]:
        d.card(x,205,w,90,title,lines)
    d.edge([(291,231),(405,231)],'запрос',(348,220),kind='control')
    d.edge([(405,272),(291,272)],'ответ / id',(348,288),kind='data')
    d.edge([(655,231),(950,231)],'поиск готового ответа',(802,219),kind='control')
    d.edge([(950,272),(655,272)],'попадание',(802,288),kind='data')
    d.edge([(1072,295),(1072,345),(40,345),(40,458),(56,458)],'промах → задание',(755,334),kind='control')
    for x,w,title,lines in [(56,235,'Допуск',['Проверка лимитов','Отказ при отсутствии ёмкости']),(405,250,'Job Store',['Задание · статус · результат','Подтверждение после commit']),(950,244,'Очередь',['Идентификаторы заданий','Доставка исполнителю'])]:
        d.card(x,433,w,90,title,lines)
    d.edge([(291,478),(405,478)],'задание',(348,465),kind='control')
    d.edge([(655,478),(950,478)],'job_id',(802,465),kind='control')
    d.rect(385,645,825,151,'#e8f4ee','#8cbdab',10)
    d.text(405,670,'ГРУППА ИСПОЛНЕНИЯ · Worker + Runtime',15,PALETTE['data'],700)
    d.card(56,692,235,92,'База знаний',['Разрешённые фрагменты','Версия и происхождение'])
    d.card(405,692,280,92,'Worker',['Получает задание и контекст','Сохраняет результат'])
    d.card(950,692,244,92,'Runtime',['Выполняет вычисление','Возвращает результат'])
    d.edge([(291,735),(405,735)],'контекст',(348,723),kind='neutral')
    d.edge([(685,718),(950,718)],'вызов',(818,706),kind='control')
    d.edge([(950,763),(685,763)],'ответ',(818,779),kind='data')
    d.edge([(1072,523),(1072,567),(835,567),(835,682),(650,682),(650,692)],'задание',(962,555),kind='control')
    d.edge([(405,706),(330,706),(330,584),(530,584),(530,523)],'результат / commit',(430,572),kind='data')
    d.card(56,928,235,74,'Метрики очереди',['Число ожидающих заданий'])
    d.card(405,928,280,74,'Контроллер масштаба',['Меняет число групп исполнения'])
    d.note(950,928,244,74,'Граница управления',['API и кэш масштабируются','отдельно от исполнения.'],kind='monitor')
    d.edge([(450,523),(450,556),(18,556),(18,965),(56,965)],kind='monitor',dash=True)
    d.text(37,849,'Состояние очереди из Job Store',14,PALETTE['monitor'],halo=True)
    d.edge([(291,965),(405,965)],'метрика',(348,953),kind='monitor',dash=True)
    d.edge([(545,928),(545,845),(1230,845),(1230,675),(1210,675)],'масштаб всей группы',(995,833),kind='monitor',dash=True)
    d.legend(1061,[(56,'control','Запрос / задание'),(340,'data','Ответ / сохранение'),(650,'neutral','Контекст'),(890,'monitor','Метрики / управление')])
    return d


def sequence():
    d=Drawing(840,'Последовательность с контурами · синтетический пример','Один запрос через несколько контуров','Группы сверху обозначают ответственность; время читается вниз. Ветви после результата не упорядочены между собой.','Клиент вызывает оркестратор, тот вызывает Worker, Worker читает Store. После возврата результата оркестратор отвечает клиенту и независимо отправляет метрику Observer. Ответ не ждёт Observer. Расстояния по вертикали не кодируют длительность.')
    for x,w,title,kind in [(290,220,'CONTROL','control'),(555,410,'DATA','data'),(1010,220,'MONITORING','monitor')]:
        d.rect(x,148,w,108,FILLS[kind],'#d7e3e7',10)
        d.text(x+15,171,title,14,PALETTE[kind],700)
    for x,w,title in [(56,169,'Клиент'),(305,190,'Оркестратор'),(570,180,'Worker'),(775,175,'Store'),(1025,190,'Observer')]:
        d.card(x,187,w,56,title)
    centers=[140,400,660,862,1120]
    for x in centers:d.parts.append(f'<line x1="{x}" y1="256" x2="{x}" y2="744" stroke="#a8bec8" stroke-width="1.2" stroke-dasharray="5 5"/>')
    d.edge([(140,300),(400,300)],'Запрос',(270,287),kind='control')
    d.edge([(400,353),(660,353)],'Выполнить',(530,340),kind='control')
    d.edge([(660,406),(862,406)],'Прочитать данные',(761,393),kind='control')
    d.edge([(862,459),(660,459)],'Данные',(761,446),kind='data',dash=True)
    d.edge([(660,512),(400,512)],'Результат',(530,499),kind='data',dash=True)
    d.rect(82,546,1118,181,'none','#a6b9c3',8)
    d.text(97,568,'PAR · независимые ветви',14,INK,700)
    d.parts.append('<line x1="82" y1="636" x2="1200" y2="636" stroke="#a6b9c3" stroke-dasharray="5 4"/>')
    d.edge([(400,607),(140,607)],'Ответ клиенту',(270,594),kind='data',dash=True)
    d.edge([(400,694),(1120,694)],'Метрика · без ожидания подтверждения',(760,681),kind='monitor',open_head=True)
    d.text(40,778,'Сплошная стрелка — вызов; пунктир — возврат; открытый наконечник — асинхронная отправка.',15)
    d.text(40,807,'PAR не задаёт взаимный порядок ветвей. Группы — роли участников, а не этапы исполнения.',15)
    return d


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output-dir',type=Path,default=ROOT/'skills/information-design/assets')
    args=p.parse_args();args.output_dir.mkdir(parents=True,exist_ok=True)
    for name,build in [('architecture-overview',architecture),('architecture-detail',detail),('data-lifecycle',lifecycle),('responsibility-map',responsibilities),('sequence-planes',sequence)]:
        target=args.output_dir/f'{name}.svg';build().save(target);print(target)

if __name__=='__main__':main()
