# eval — оценка качества

- `dataset/` — 64 references to saved full-text event-corpus records × four isolated synthetic eval fixtures (256 provisional pairs; evidence references and limits in `dataset/README.md`). These fixtures are distinct from product demo candidates in `docs/product/demo-clients.md`.
- `scripts/` — прогон метрик.
- `reports/` — результаты прогонов.

Метрики:

| Метрика | Что меряет |
|---|---|
| precision@5, nDCG | Качество отбора и ранжирования под клиента |
| Доля утверждений с источником | Связь выводов с первоисточниками |
| Доля карточек, прошедших критика с первого раза | Качество черновика |
| Расхождения чисел с источником | Фактологические ошибки |
| Качество на неполных профилях | Устойчивость к шумным данным |
| Токены и время на карточку | Стоимость и скорость |

Метрики по текущим меткам нельзя выдавать за human-validated качество: метки основаны на сохранённом extracted event, его modality/evidence offsets и явно заданных синтетических exposure rules. Extraction сам по себе ошибается; разметка не прошла независимую доменную проверку. После product/domain review заморозить labels и отдельно зафиксировать blind holdout. Валидатор требует локальный ignored SQLite corpus; при его отсутствии воспроизводимость offset-проверки ограничена. Условия издателей см. в корневом `THIRD_PARTY_NOTICES.md`.
