# Аудит 113 региональных публикаций Radar

Серверный прогон radar-regional-shared-baseline-01, коммит 5c4f4d3. Результаты по каждой публикации из сохранённых артефактов и разметки benchmark_v03.links.

Разметка review_worthy задаёт пары «публикация — компания» для проверки Discovery. Для Semantic эталонных решений в этом срезе нет. Колонка Discovery считает пары «событие — компания», а колонка «Совпало с разметкой» считает уникальные пары «публикация — компания».

## Результат

Из 113 публикаций 80 дали 86 событий. Из 574 размеченных пар «публикация — компания» 121 не получила ни одного события по публикации, 448 остались в Discovery Reserve, пять дошли до Semantic. Среди 448 потерь Discovery 113 пришлись на публикации, где у всех событий были непригодные координаты, а 335 не набрали порог при наличии пригодных цитат. Все 28 фактически отправленных пар относятся к одному событию FESCO. Semantic вернул 19 `thematic_needs_evidence` и 9 `no_match`. Карточки не генерировались.

Из 33 публикаций без событий 25 получили `insufficient` после успешного Light и предложения моделью событий. Шесть ответов не содержали обязательного поля `information_gaps`, один запрос Light получил HTTP 500, одну публикацию Light осознанно пропустил. На сохранённых ответах добавление только пустого `information_gaps` восстановило семь событий в пяти публикациях при прежних правилах проверки событий.

В 17 принятых событиях конец точной цитаты из заголовка выходит за длину заголовка. Corpus принял их из-за поведения среза Python, а Discovery отверг все 1 955 пар этих событий. Исправление одних координат в офлайн-пересчёте сохранило 28 пар в очереди. После починки координат и условного снижения порога с 15 до 5 в очередь попали 225 пар. Из них 54 размечены как review_worthy, 171 не размечена. Размеченных отрицательных пар в этом срезе нет. Нужны также правила отбора применимости по товару, операции, отрасли и географии.

## По публикациям


| № | Публикация | Event Corpus | Событий | Причина или отброшенные кандидаты | Размечено пар | В Semantic | Совпало с разметкой |
| ---: | --- | --- | ---: | --- | ---: | ---: | ---: |
| 1 | [Объявлен отзыв серии препарата Вертран](https://ns1.roszdravnadzor.gov.ru/i/upload/images/2026/11/12/1794472996.92412-1-743377.pdf) | completed | 1 | — | 3 | 0 | 0 |
| 2 | [На Камчатке продолжают сооружать газопровод для котельных Вилючинского округа](https://www.gazprommap.ru/official/news/detail/item/4460/) | completed | 1 | — | 1 | 0 | 0 |
| 3 | [ЕЭК временно приостановила антидемпинговую меру на диоксид титана из Китая](https://docs.eaeunion.org/upload/iblock/893/7uihto6civn6pr48hi4581p5708myox3/AD38R1_notice_susp.pdf) | completed | 1 | — | 5 | 0 | 0 |
| 4 | [Изменились правила проектирования наземных и подземных автостоянок](https://nav.tn.ru/cloud/iblock/f27/f2701c0dea817a8b566e5969ae4988c3/SP-113.13330.2023-_Izmenenie-_-4_.pdf) | completed | 1 | — | 17 | 0 | 0 |
| 5 | [В Верхней Синячихе запустили выпуск бакелизированной фанеры](https://sveza.com/press-center/news/sveza-zapustila-na-srednem-urale-proizvodstvo-bakelizirovannoy-fanery-/) | completed | 1 | — | 1 | 0 | 0 |
| 6 | [Соликамск принимает шесть новых автобусов НЕФАЗ](https://permkrai.ru/news/v-solikamsk-po-natsproektu-postupilo-shest-novykh-avtobusov/) | failed | 0 | ValidationError | 2 | 0 | 0 |
| 7 | [Проект производства реагентов в Дзержинске прошёл экспертизу](https://pravda-nn.ru/news/zavod-po-proizvodstvu-razlichnyh-reagentov-postroyat-v-dzerzhinske/) | completed | 1 | — | 9 | 0 | 0 |
| 8 | [Свердловская область приняла первые 25 автобусов по льготному лизингу](https://midural.ru/news/on_the_eve/page1/document321181/) | completed | 2 | — | 2 | 0 | 0 |
| 9 | [Магнит открыл новый распределительный центр в Обухове](https://www.magnit.com/ru/media/press-releases/magnit-otkryl-novyy-raspredelitelnyy-tsentr-v-podmoskove/) | completed | 1 | — | 10 | 0 | 0 |
| 10 | [ЕЭК опубликовала импортные квоты на отдельные мясные товары на 2027 год](https://docs.eaeunion.org/upload/iblock/6ef/bjuisjsr1r1axoah00c72ezdf1bxszkl/Reshenie-Kollegii-_-110-ot-25-avgusta-2026-g.pdf) | completed | 1 | — | 1 | 0 | 0 |
| 11 | [Wildberries требует уникальный серийный номер для техники из перечня](https://mow-static-cdn.geobasket.ru/vol20/offers/prd/product/103/7c5a5411-2f0f-4218-8228-2c78af6c7af7.pdf) | completed | 1 | — | 12 | 0 | 0 |
| 12 | [СберЛизинг объявил четыре сделки по автобусам для Махачкалы](https://www.sberleasing.ru/about/news/2026/sberleasing-postavit-54-novykh-avtobusa-v-makhachkalu/) | completed | 1 | — | 2 | 0 | 0 |
| 13 | [Временно ограничен экспорт ряда нефтехимических продуктов](https://www.garant.ru/hotlaw/federal/2290166/) | completed | 1 | — | 3 | 0 | 0 |
| 14 | [Мост через Красивую Мечу открыли после капитального ремонта](https://russianhighways.ru/press/news/155926/) | completed | 1 | — | 8 | 0 | 0 |
| 15 | [Ozon открыл экспресс-доставку крупных товаров в ряде городов](https://seller.ozon.ru/media/news/otpravljajte-tovary-do-100-kg-s-ehkspress-dostavkoj/) | completed | 2 | subject_not_in_evidence ×1 | 12 | 0 | 0 |
| 16 | [На декабрь–май установлены квоты на вывоз отдельных удобрений](https://www.garant.ru/files/0/1/2293510/1457_ot_05_11_2026.pdf) | completed | 1 | — | 3 | 0 | 0 |
| 17 | [В терминале Эльга открыли новые мощности перевалки угля](https://www.mintrans.gov.ru/press-center/news/12946) | insufficient | 0 | subject_not_in_evidence ×2 | 3 | 0 | 0 |
| 18 | [В Путилове заработал овощной агроагрегатор X5](https://mediahub.x5.ru/news/x5-zapustila-pervyj-agroagregator-v-leningradskoj-oblasti) | failed | 0 | ValidationError | 3 | 0 | 0 |
| 19 | [Остановлено обращение двух серий Пиридоксина](https://79reg.roszdravnadzor.gov.ru/i/upload/images/2026/11/16/1794820112.32835-1-1886719.pdf) | completed | 1 | — | 3 | 0 | 0 |
| 20 | [Ограничения для фур на Южном Урале продлили из-за снегопада](https://max.ru/roads74/AaIWPftdS3I) | completed | 1 | — | 4 | 0 | 0 |
| 21 | [Росрыболовство обновило данные по вылову на начало ноября](https://fish.gov.ru/news/2026/11/03/operativnye-dannye-rossijskie-rybaki-dobyli-pochti-4-mln-tonn-ryby-s-nachala-goda/) | completed | 1 | — | 6 | 0 | 0 |
| 22 | [В Новосибирской области ограничили продажу энергетиков на отдельных мероприятиях](https://publication.pravo.gov.ru/document/5400202609300005) | insufficient | 0 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 23 | [СЖД восстановила движение на участке Черёмуха — Виледь](https://www.interfax.ru/russia/1129472) | completed | 1 | — | 3 | 0 | 0 |
| 24 | [Минтранс уточнил порядок грузоперевозок через Керченский пролив](https://www.mintrans.gov.ru/press-center/news/13178) | completed | 2 | subject_not_in_evidence ×2 | 4 | 0 | 0 |
| 25 | [«Свеза» изменила схему контейнерной отгрузки фанеры в Вологодской области](https://infranomica.ru/2026/10/28/sveza-na-vologodchine-izmenila-shemu-otgruzki-fanery/) | completed | 1 | — | 3 | 0 | 0 |
| 26 | [Яндекс расширил географию программы Комбо для ресторанов](https://yandex.com/support/eda-vendor-ru/ru/tools/plus) | completed | 1 | — | 1 | 0 | 0 |
| 27 | [В Невинномысске начался выпуск промышленного реагента НТФ](https://frprf.ru/press-tsentr/novosti/na-stavropole-blagodarya-frp-zapustili-proizvodstvo-promyshlennoy-kisloty-dlya-toplivno-energetiches/) | completed | 1 | — | 5 | 0 | 0 |
| 28 | [Правительство утвердило этапы маркировки товаров для дома и интерьера](https://www.garant.ru/hotlaw/federal/2282451/) | completed | 1 | — | 12 | 0 | 0 |
| 29 | [Кооператив из Приамурья отправил первую партию охлаждённых сырков и творога в Китай](https://milknews.ru/index/molochnye-produkty/amur-kitay-tvorog.html) | insufficient | 0 | subject_not_in_evidence ×1 | 6 | 0 | 0 |
| 30 | [GWM начал операции на складе запчастей в Клину](https://haval.ru/about/media/gwm-rasshiriaet-skladskuiu-infrastrukturu-v-rossii/) | completed | 1 | — | 6 | 0 | 0 |
| 31 | [Для ввоза части молочной продукции из ЕАЭС требуется номер партии](https://docs.crpt.ru/gismt/Что_нового_в_системе_02_11_2026_06_11_2026/#генерация-и-указание-номера-партии-при-импорте-молочной-продукции-из-еаэс) | failed | 0 | gateway_500 | 4 | 0 | 0 |
| 32 | [Построен межпоселковый газопровод для четырёх поселений под Самарой](https://63gaz.ru/news/13264/) | insufficient | 0 | subject_not_in_evidence ×1 | 1 | 0 | 0 |
| 33 | [В поисковой ЕПК появился новый вариант настройки таргетинга](https://b2b.yandex.ru/adv/news/obnovlenie-targetingov-epk) | completed | 1 | — | 2 | 0 | 0 |
| 34 | [Обновлены требования к мастерским по контрольным устройствам транспорта](https://pravo.ppt.ru/prikaz/mintrans/n-401-346539) | completed | 1 | — | 3 | 0 | 0 |
| 35 | [Поставщик FORTEZA сообщил о сертификации линейки для транспортных объектов](https://forteza.ru/news/novyj_sertifikat_sootvetstviya_trebovaniyam_transportnoj_bezopasnosti) | completed | 1 | — | 1 | 0 | 0 |
| 36 | [Утверждён поэтапный переход на электронную приёмку в закупках у МСП по 223-ФЗ](https://www.garant.ru/products/ipo/prime/doc/415184577/) | completed | 1 | — | 25 | 0 | 0 |
| 37 | [В Ижемском районе поставщик приостановил льготные поставки твёрдого топлива](https://www.bnkomi.ru/data/news/201272/) | insufficient | 0 | modality_needs_review ×1, subject_not_in_evidence ×2 | 1 | 0 | 0 |
| 38 | [До конца декабря установлена нулевая вывозная пошлина на отдельное зерно](https://base.garant.ru/414944878/) | failed | 0 | ValidationError | 4 | 0 | 0 |
| 39 | [В Ленинградской области рекомендовали временные лимиты отпуска топлива](https://www.rbc.ru/spb_sz/14/11/2026/6af1beef6c94d30be453bb9c) | insufficient | 0 | subject_not_in_evidence ×1 | 8 | 0 | 0 |
| 40 | [Магнит отправил в Магадан сто контейнеров для зимнего запаса](https://www.magnit.com/ru/media/press-releases/magnit-otpravil-v-magadan-100-konteynerov-tovarov-dlya-snabzheniya-svoikh-magazinov-v-zimniy-period/) | completed | 1 | — | 15 | 0 | 0 |
| 41 | [Росатом завершил выкуп доли в группе Дело](https://www.delo-group.ru/news/26034/) | completed | 1 | — | 3 | 0 | 0 |
| 42 | [В Новомосковске открылся центр производства труб ПВХ-О](https://www.polyplastic.ru/press/news/2026/11/20/item25179) | completed | 1 | — | 3 | 0 | 0 |
| 43 | [Петербургский металлообработчик привлёк лизинг для обновления оборудования](https://msp-leasing.ru/news/predpriyatie-obrabatyvayushchey-promyshlennosti-na-20-uvelichit-proizvodstvo-pri-pomoshchi-lgotnogo-/) | completed | 1 | subject_not_in_evidence ×1 | 2 | 0 | 0 |
| 44 | [Старт регулярных контейнерных шаттлов из Китая в Артём](https://logoper.ru/press-center/news/tlts-artyem-svyazali-s-kitaem-regulyarnymi-poezdami-shattlami/) | completed | 1 | — | 5 | 0 | 0 |
| 45 | [В Коврове открыли третью очередь производства распределительных устройств](https://www.nec.pro/press/news/moselektroshchit-otkryl-tretyu-ochered-zavoda-vo-vladimirskoy-oblasti/) | completed | 1 | — | 2 | 0 | 0 |
| 46 | [Wildberries запустил оплату закупок через агентский факторинг](https://seller.wildberries.ru/instructions/ru/ru/material/money-for-purchases-agency-factoring) | completed | 1 | — | 14 | 0 | 0 |
| 47 | [На Енисее временно ограничивали проезд фур из-за гололёда](https://www.interfax-russia.ru/siberia/news/uchastok-federalnoy-trassy-zakryli-dlya-avtobusov-i-gruzovikov-v-krasnoyarskom-krae) | completed | 1 | — | 4 | 0 | 0 |
| 48 | [На Новокузнецкой ГТЭС завершили ремонт двух компрессоров](https://sibgenco.online/news/element/v-kuzbasse-povysili-nadezhnost-energosnabzheniya-posle-modernizatsii-oborudovaniya-novokuznetskoy-gt/) | insufficient | 0 | subject_not_in_evidence ×1 | 3 | 0 | 0 |
| 49 | [Контур повысил временное вознаграждение партнёрам сервиса факторинга](https://kontur.ru/press/news/89209-konturfaktoring_voznagrazhdenie_30_do_konca_goda) | failed | 0 | ValidationError | 2 | 0 | 0 |
| 50 | [В Грозном открылась швейная фабрика ВАСТ](https://grozny-inform.ru/news/society/183544/) | completed | 1 | — | 12 | 0 | 0 |
| 51 | [Под Новосибирском готовят к запуску завод бытовой техники Leran](https://infopro54.ru/news/proizvodstvo-bytovoj-tehniki-skoro-zapustyat-pod-novosibirskom/) | completed | 1 | — | 1 | 0 | 0 |
| 52 | [Изменён порядок подтверждения сведений о производителях некоторых маркированных товаров](https://www.garant.ru/hotlaw/federal/2289591/) | completed | 1 | — | 13 | 0 | 0 |
| 53 | [Росстат сообщил о снижении августовского выпуска стиральных машин и холодильников](https://rosstat.gov.ru/storage/mediabank/146_23-09-2026.html) | insufficient | 0 | date_not_in_evidence ×2 | 1 | 0 | 0 |
| 54 | [В Кашире анонсировали вторую очередь завода гофрокартона](https://mii.mosreg.ru/sobytiya/novosti-ministerstva/proizvodstvo-gofrokartona-v-kashire-zapustyat-vtoruyu-ochered-v-noyabre-etogo-goda/amp) | completed | 2 | — | 1 | 0 | 0 |
| 55 | [Белгородский муниципальный заказ перешёл на новую площадку малых закупок](https://www.umz31.ru/news/new_platform_little_zakupok) | insufficient | 0 | subject_not_in_evidence ×1 | 11 | 0 | 0 |
| 56 | [Три дороги Башкортостана временно закрывали для грузовиков](https://max.ru/mchsrb/AaITS_U6Luw) | insufficient | 0 | modality_needs_review ×1 | 4 | 0 | 0 |
| 57 | [Сбер запустил факторинг для индийских предприятий](https://sberfactoring.ru/about/press-center/sberbank-zapustil-faktoring-v-indii/) | completed | 1 | — | 13 | 0 | 0 |
| 58 | [Ozon переводит FBS на новый порядок выбора срока отгрузки](https://seller.ozon.ru/media/news/fbs-otmenim-rek-slot-s-2611/) | completed | 1 | subject_not_in_evidence ×2 | 13 | 0 | 0 |
| 59 | [Остатки отдельных товаров четвёртой волны маркируют до конца ноября](https://markirovka.ru/knowledge/tovarnye-gruppy/legkaya-promishlennost/etapy-i-sroki-markirovki-tovarov-legkoy-promyshlennosti) | completed | 2 | subject_not_in_evidence ×1 | 12 | 0 | 0 |
| 60 | [Русклимат начал продажи циркуляционных насосов](https://www.rusklimat.ru/news/2026-09-11-flagmany-rusklimata-vyshli-na-rynok-nasosnogo-oborudovaniya) | completed | 1 | — | 2 | 0 | 0 |
| 61 | [Болид обновил рабочие места операторов противопожарного мониторинга](https://bolid.ru/about/news/2026/10/29/news_1868.html) | completed | 1 | — | 1 | 0 | 0 |
| 62 | [На подъезде к Усинску временно ограничивали движение из-за ремонта моста](https://komiinform.ru/news/302439) | completed | 1 | — | 8 | 0 | 0 |
| 63 | [Балтика поэтапно обновляла упаковку одной позиции](https://corporate.baltika.ru/wp-content/uploads/2026/08/legenda-ostaetsya_baltika-9-predstala-v-novom-oblike_b9_restajling_18082026-z8fgus.pdf) | insufficient | 0 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 64 | [В сентябре временно ограничивали выезд в сторону Ларса](https://15.mchs.gov.ru/deyatelnost/press-centr/operativnaya-informaciya/5831944) | insufficient | 0 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 65 | [Паром Самара — Рождествено приостанавливает движение на сутки](https://www.samara.kp.ru/online/news/7291783/) | insufficient | 0 | subject_not_in_evidence ×2 | 4 | 0 | 0 |
| 66 | [На Автоторе запущена серийная сборка HAVAL H9](https://haval.ru/about/media/startovalo-lokal-noe-proizvodstvo-ramnogo-vnedorozhnika-haval-h9/) | insufficient | 0 | subject_not_in_evidence ×2 | 4 | 0 | 0 |
| 67 | [Альфа-Капитал провела сделку с цифровыми правами как доверительный управляющий](https://alfabank.ru/news/t/release/alfa-bank-i-alfa-kapital-rasshiryayut-vozmozhnosti-ispolzovaniya-tsfa-v-doveritelnom-upravlenii/) | completed | 1 | — | 2 | 0 | 0 |
| 68 | [Болид начал поставки резервированных источников питания на DIN-рейку](https://bolid.ru/about/news/2026/11/23/news_1865.html) | completed | 1 | — | 2 | 0 | 0 |
| 69 | [Весенний лимит нагрузки на ось на дорогах Татарстана](https://mindortrans.tatarstan.ru/index.htm/news/2505394.htm) | insufficient | 0 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 70 | [Фирма 1С обновила сертификацию совместимости с платформой 8.5](https://1c.ru/news/info.jsp?id=35175) | insufficient | 0 | subject_not_in_evidence ×1 | 1 | 0 | 0 |
| 71 | [Директ API изменил валидацию текста быстрых ссылок](https://yandex.ru/dev/direct/doc/ru/changelog) | skipped | 0 | Light SKIP | 3 | 0 | 0 |
| 72 | [Минтранс утвердил форму для дополнительного отбора городов по льготному лизингу](https://www.mintrans.gov.ru/file/572868) | insufficient | 0 | subject_not_in_evidence ×1 | 2 | 0 | 0 |
| 73 | [В Директе можно фиксировать фразы в персонализированных объявлениях](https://b2b.yandex.ru/adv/news/bolshe-vozmozhnostey-personalizatsii-obyavleniy) | completed | 1 | — | 2 | 0 | 0 |
| 74 | [Паром через реку Яну приостанавливает работу на ледостав](https://www.rzd-partner.ru/news/v-magadanskoy-oblasti-s-20-noyabrya-zakroyut-paromnuyu-perepravu-cherez-reku-yana/) | completed | 1 | — | 4 | 0 | 0 |
| 75 | [АвтоВАЗ скорректировал годовой план производства](https://www.interfax.ru/business/1130418) | completed | 1 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 76 | [ГТЛК и Минтранс запустили льготный лизинг автобусов на 2026 год](https://www.gtlk.ru/press_room/news/gtlk-i-mintrans-rossii-nachali-realizatsiyu-programmy-lgotnogo-lizinga-avtobusov-v-ramkakh-natsproek/) | completed | 2 | — | 2 | 0 | 0 |
| 77 | [Оператор маркировки разъяснил случай модернизации ноутбука](https://markirovka.ru/community/markirovka-radioelektronnoy-produktsii/markirovka-tovara-v-svyazi-s-modernizatsiya-komplektatsiya-noutbukov-ustanovka-programmnogo-obespech) | insufficient | 0 | subject_not_in_evidence ×1 | 3 | 0 | 0 |
| 78 | [Автодор объявил тестирование весогабаритных пунктов на М-12](https://russianhighways.ru/press/news/156907/) | completed | 1 | — | 4 | 0 | 0 |
| 79 | [Продлён добровольный эксперимент по маркировке автокомпонентов](https://asroad.org/news/novosti-rynka/v-rossii-prodlen-eksperiment-po-markirovke-avtokomponentov/) | completed | 1 | — | 3 | 0 | 0 |
| 80 | [Краснодарский завод запланировал увеличение отгрузки органобентонита](https://kuban.rbc.ru/krasnodar/freenews/6984a7799a79470c6a31e59f) | completed | 1 | — | 5 | 0 | 0 |
| 81 | [В Ильинке запустили вторую очередь завода полиэтиленовых труб](https://www.interfax-russia.ru/far-east/news/dalnevostochnyy-zavod-polietilenovyh-trub-zapustil-ii-ochered-proizvodstva) | insufficient | 0 | subject_not_in_evidence ×1 | 3 | 0 | 0 |
| 82 | [Яндекс Еда скрывает позиции меню с неполными сведениями](https://mobi.yandex.com/support/eda-vendor-ru/ru/menu/platform-economy) | insufficient | 0 | subject_not_in_evidence ×1 | 1 | 0 | 0 |
| 83 | [CARCADE возобновила приём заявок на лизинг техники по программе Автопром](https://www.carcade.com/about/press/carcade-vozobnovlyaet-priyem-zayavok-na-lgotnyy-lizing-po-programme-avtoprom-minpromtorga-rossii-na-) | completed | 1 | subject_not_in_evidence ×1 | 2 | 0 | 0 |
| 84 | [HAVAL PRO начал продажи H7 в комплектации Космо](https://haval.ru/about/media/haval-h7-kosmo-start-prodazh/) | completed | 1 | — | 1 | 0 | 0 |
| 85 | [X5 расширяет ассортимент вина малых российских хозяйств](https://www.x5.ru/ru/news/x5-podderzhit-maloe-rossijskoe-vinodeliena-bolshoj-polke/) | completed | 1 | — | 4 | 0 | 0 |
| 86 | [Роспотребнадзор разъяснил новые санитарные правила для общепита](https://zpp.rospotrebnadzor.ru/news/federal/593840) | completed | 1 | subject_not_in_evidence ×1 | 1 | 0 | 0 |
| 87 | [Болид выпустил блоки для противодымной вентиляции](https://bolid.ru/about/news/2026/10/26/news_1850.html) | completed | 1 | — | 3 | 0 | 0 |
| 88 | [ТЕХНОНИКОЛЬ объявила об обновлении линий каменной ваты в Заинске](https://www.tn.ru/about/press/news/bolee-polumilliarda-rubley-napravit-tekhnonikol-na-razvitie-proizvodstva-kamennoy-vaty-v-tatarstane/) | completed | 1 | — | 14 | 0 | 0 |
| 89 | [Под Уфой открылось производство гофроупаковки](https://en.oezalga.ru/production-of-corrugated-packaging-has-been-opened-in-the-sez-alga/) | completed | 1 | — | 1 | 0 | 0 |
| 90 | [Подписаны соглашения по двум зерновым терминалам в Приморье](https://mintrans.gov.ru/press-center/branch-news/9414) | insufficient | 0 | subject_not_in_evidence ×1 | 7 | 0 | 0 |
| 91 | [Росэл запустил серию алюминиевых компонентов для электроники](https://www.rostec.ru/media/news/rostekh-zapustil-seriynoe-proizvodstvo-vysokotochnykh-alyuminievykh-detaley-dlya-radioelektroniki/) | completed | 1 | — | 2 | 0 | 0 |
| 92 | [На М‑12 в Башкортостане открылась новая зона дорожного сервиса](https://russianhighways.ru/press/news/155858/) | completed | 1 | — | 4 | 0 | 0 |
| 93 | [ОДК-Сервис объявил план расширения ремонта промышленных двигателей](https://www.uecrus.com/press/odk-servis-narashchivaet-proizvodstvennye-moshchnosti-dlya-osvoeniya-novykh-vidov-remonta-dvigateley/) | failed | 0 | ValidationError | 1 | 0 | 0 |
| 94 | [Вступил в действие новый ГОСТ на изделия из санитарной керамики](https://protect.gost.ru/gost/details/cd59270f-7415-475b-b8a2-703e05797b71) | completed | 1 | — | 18 | 0 | 0 |
| 95 | [Лесосибирский завод готовит серийные поставки пеллет и древесных брикетов](https://www.frp-krsk.ru/watch-news?id=57) | completed | 1 | subject_not_in_evidence ×2 | 1 | 0 | 0 |
| 96 | [СИБУР разработал марку полиэтилена для фитингов инженерных сетей](https://sibur.ru/ru/press-center/news-and-press/sibur-razrabotal-marku-polietilena-dlya-proizvodstva-fitingov-inzhenernykh-setey/) | completed | 1 | — | 6 | 0 | 0 |
| 97 | [Оператор объяснил, когда допустим короткий код маркировки электроники](https://markirovka.ru/knowledge/tovarnye-gruppy/radioelektronika/sostav-koda-markirovki-radioelektronika) | insufficient | 0 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 98 | [РСХБ Факторинг и Теплицы России подписали соглашение о сотрудничестве](https://asfact.ru/news/rshb-faktoring-i-assocziacziya-tepliczy-rossii-zaklyuchili-soglashenie-o-sotrudnichestve-na-vystavke-zolotaya-osen-2026/) | completed | 1 | — | 3 | 0 | 0 |
| 99 | [Первые партии обновлённой LADA Vesta Sport начали поступать дилерам](https://www.lada.ru/press-releases/122361) | completed | 1 | subject_not_in_evidence ×1 | 1 | 0 | 0 |
| 100 | [Мантуровский фанерный комбинат возобновил работу после модернизации](https://xn--80aegj1b5e.xn--p1ai/publication/manturovskiy-fanernyy-kombinat-vveli-v-stroy-posle-modernizacii) | completed | 1 | — | 2 | 0 | 0 |
| 101 | [Диадок запустил автоматическое подключение двух зарубежных операторов ЭДО](https://kontur.ru/press/news/89527-avtomaticheskij_rouming_v_transgranichnom_edo) | insufficient | 0 | modality_needs_review ×1 | 14 | 0 | 0 |
| 102 | [X5 приобрела дистрибьюторов группы Город 77](https://www.x5.ru/ru/news/h5-priobrela-gruppu-kompanij-gorod-77/) | completed | 1 | — | 16 | 0 | 0 |
| 103 | [Открыт переход к лицензированию оптовой торговли табачной продукцией](https://www.consultant.ru/document/cons_doc_LAW_449350/0cee71e5dcd67048e06219e28b4b65017745f882/) | failed | 0 | ValidationError | 1 | 0 | 0 |
| 104 | [ММК начал выпуск атмосферостойкого проката](https://mmk.ru/ru/press-center/news/mmk-nachal-proizvodstvo-produktsii-iz-atmosferostoykoy-stali/) | completed | 1 | — | 3 | 0 | 0 |
| 105 | [На переходе Адлер выделили полосы для машин с сельхозгрузами](https://www.kommersant.ru/doc/9112936) | completed | 1 | subject_not_in_evidence ×1 | 4 | 0 | 0 |
| 106 | [Временный режим вывоза авиационного топлива](https://government.ru/news/58885/) | completed | 1 | — | 6 | 0 | 0 |
| 107 | [Контейнерный поезд связал Краснодарский край с морским сервисом в Китай](https://www.fesco.ru/ru/press-center/news/fesco-otpravila-pervyy-konteynernyy-poezd-s-eksportnymi-gruzami-iz-krasnodarskogo-kraya-v-kitay-cher/) | completed | 1 | — | 12 | 28 | 5 |
| 108 | [В октябре продажи новых легковых автомобилей составили 132,9 тыс.](https://www.autostat.ru/press-releases/63433/) | completed | 1 | — | 1 | 0 | 0 |
| 109 | [Объявлено о возобновлении двух программ поддержки продаж автотехники](https://www.mintrans.gov.ru/press-center/branch-news/9701) | insufficient | 0 | subject_not_in_evidence ×1 | 2 | 0 | 0 |
| 110 | [Ozon продлил специальные условия для одежды до января 2028 года](https://seller.ozon.ru/media/news/prodlili-lgoty-dlja-fashion-tovarov-do-2028--goda/) | completed | 1 | — | 12 | 0 | 0 |
| 111 | [ФНС разъяснила новый порядок документов на прослеживаемые товары из ЕАЭС](https://www.nalog.gov.ru/rn25/news/activities_fts/16662882/) | completed | 1 | — | 15 | 0 | 0 |
| 112 | [Вологдаоблэнерго объявило закупку пеллет для двух территориальных участков](https://zakupki.kontur.ru/D53525372678260002330000) | completed | 1 | — | 2 | 0 | 0 |
| 113 | [В Дмитровском округе ввели первые производственно-складские корпуса](https://mosreg.ru/sobytiya/novosti/organy/ministerstvo-investiciy-i-innovaciy/novye-rabochie-mesta-poyavyatsya-v-dmitrovskom-okruge-posle-zapuska-skladov-i-cekhov) | insufficient | 0 | subject_not_in_evidence ×1 | 2 | 0 | 0 |
