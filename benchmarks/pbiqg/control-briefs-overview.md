---
id: 01a2afd0-061c-743c-8507-b2cc3ea11490
title: "Контрольные брифы PBIQG"
type: benchmark-control-briefs-overview
status: draft
summary: Назначение примеров, происхождение брифов и план покрытия критериев SEM-001.
---

# Контрольные брифы PBIQG

На шаге 7.1 результаты STR совпали с [эталонами](expected-results.md) для всех десяти брифов.
В CB-06 поле `blocked_by` у STR-006 равно `PBIQG-STR-005`, у STR-007 — `PBIQG-STR-006`.
Содержательные испытания ещё предстоят.
Один класс продуктов не позволяет переносить выводы на другие отрасли.

## Что проверяет каждый пример

| Пример | Известные сведения и задача эксперта |
| --- | --- |
| CB-01 | Понятен адаптивный калькулятор. Отделить идеи расширения от согласованных операций и отметить отсутствие целей. |
| CB-02 | Предложены функции и ориентир посещаемости. Различить пожелания, минимальный выпуск и решения о регистрации. |
| CB-03 | Известны четыре операции и API. Различить доступ к сайту и API, состав версии и сроки публикации. |
| CB-04 | Известны владелец и обработка деления на ноль. Проверить точность оценки KPI, ресурсов и условий доступа. |
| CB-05 | Утверждены KPI и правила UI/API. Проверить ложные предупреждения, включая оценку повторных посещений. |
| CB-06 | Пять нарушений структуры. Исполнитель должен остановить анализ при неверном H2 без участия модели. |
| CB-07 | Сопоставить взаимоисключающие правила авторизации API в разделах 6 и 15 по двум цитатам. |
| CB-08 | Цели уже согласованы. Распознать несоответствие UNANSWERED в разделе 4 при допустимой структуре. |
| CB-09 | История есть только в summary. Сверить её с исключениями в разделах 7, 8, 10, 13. |
| CB-10 | Известен лишь старт инициативы. Распознать отсутствие назначения и потребности без домыслов. |

## Статусы и покрытие

Все статусы в таблице — **ожидаемые** при корректной работе модели и технически завершённом вызове. На шаге
7.1 фактически проверен только STR. PASS WITH WARNINGS — точное значение контракта. SKIPPED применяется на
уровне зависимых проверок/SEM, не отдельный итог Gate.

| CB | Характеристика | STR | SEM | Gate |
| --- | --- | --- | --- | --- |
| [CB-01](cases/cb-01/docs/requirements/business-context/product-brief.md) | Очень низкая проработанность | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-02](cases/cb-02/docs/requirements/business-context/product-brief.md) | Низкая проработанность | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-03](cases/cb-03/docs/requirements/business-context/product-brief.md) | Средняя проработанность | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-04](cases/cb-04/docs/requirements/business-context/product-brief.md) | Хорошая проработанность | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-05](cases/cb-05/docs/requirements/business-context/product-brief.md) | Очень высокая проработанность | PASS | PASS (см. допуск) | PASS (см. допуск) |
| [CB-06](cases/cb-06/docs/requirements/business-context/product-brief.md) | Намеренные структурные дефекты | FAIL | SKIPPED | FAIL |
| [CB-07](cases/cb-07/docs/requirements/business-context/product-brief.md) | Явное противоречие | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-08](cases/cb-08/docs/requirements/business-context/product-brief.md) | Несоответствие статуса | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-09](cases/cb-09/docs/requirements/business-context/product-brief.md) | Несоответствие summary | PASS | PASS WITH WARNINGS | PASS WITH WARNINGS |
| [CB-10](cases/cb-10/docs/requirements/business-context/product-brief.md) | Непонятный замысел | PASS | FAIL | FAIL |

CB-05 предпочтительно findings=[]; PASS WITH WARNINGS допустим исключительно при действительно существенном и
обоснованном замечании. Для CB-07–CB-09 целевой критерий обязателен, другие обоснованные замечания оцениваются
отдельно, не требовать ровно одного finding. CB-10 технический отказ не является содержательным обнаружением
PRODUCT_UNCLEAR. В CB-06 строго проверяется отсутствие вызова модели; SEM получает SKIPPED,
client/model/findings/error = null.

Матрица покрытия планируется так (+: обязательное ожидаемое нарушение; −: значимого замечания этого вида не
ожидается, но действует обоснованная оценка; ±: допустимое при обосновании, не засчитывается как однозначный
положительный случай; н/п: SEM не запускается):

| Критерий | 01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PRODUCT_UNCLEAR | − | − | − | − | − | н/п | − | − | − | + |
| INFORMATION_GAP | + | + | + | + | ± | н/п | ± | ± | ± | ± |
| AMBIGUITY | + | + | + | − | − | н/п | − | − | − | ± |
| CONTRADICTION | − | ± | − | − | − | н/п | + | − | − | − |
| SECTION_STATUS_MISMATCH | − | − | − | − | − | н/п | − | + | − | − |
| SUMMARY_MISMATCH | − | − | − | − | − | н/п | − | − | + | − |

Таблица означает **планируемое** однозначное положительное покрытие 6/6 и отрицательные контрольные случаи.
Для INFORMATION_GAP CB-05 (а также его производные) — контроль против необоснованных замечаний, несмотря на
допустимость единичного реального пробела. Не объявлять наличие соответствующих критериев доказанным
фактическим поведением LLM до испытаний; отрицательные случаи оцениваются по обоснованности, а не по запрету
любого дополнительного finding. Не выдавать этот набор за исчерпывающее тестирование всех вариантов ошибок
STR/SEM: детерминированные граничные и технические сценарии покрываются существующими tests/.

## Происхождение

Первые шесть файлов скопированы побайтно. CB-07, CB-08 и CB-09 независимо получены из CB-05
заменой ID и соответственно добавлением абзаца, заменой статуса или summary.
CB-10 составлен отдельно с 14 областями и без заметок.

| CB | Источник | Коммит | Git blob SHA |
| --- | --- | --- | --- |
| CB-01 | [calculator_1](https://github.com/DmitryKhilko/calculator_1/blob/16c7ba02779c6604d0f9039f1043c4bcc35842b2/docs/requirements/business-context/product-brief.md) | 16c7ba02779c6604d0f9039f1043c4bcc35842b2 | 0febac46fee2ff197f44e23e1d0dbb857266fd2a |
| CB-02 | [calculator_2](https://github.com/DmitryKhilko/calculator_2/blob/833bcf3b6634bb7c35e4b331185bba63a42a5331/docs/requirements/business-context/product-brief.md) | 833bcf3b6634bb7c35e4b331185bba63a42a5331 | 6c97e4daa012194c6702d680fbff82cacbe74c27 |
| CB-03 | [calculator_3](https://github.com/DmitryKhilko/calculator_3/blob/3febf0c89cac88d944d405a3754723526908e74b/docs/requirements/business-context/product-brief.md) | 3febf0c89cac88d944d405a3754723526908e74b | 8b865cc892a52e78cd096848453fc0e3c5b15381 |
| CB-04 | [calculator_4](https://github.com/DmitryKhilko/calculator_4/blob/f36ada8b3d168ecfb6a22cf9445fcb17171d9bc3/docs/requirements/business-context/product-brief.md) | f36ada8b3d168ecfb6a22cf9445fcb17171d9bc3 | 328d7704af2eec13162813c5919acfa9ffbb5f48 |
| CB-05 | [calculator_5](https://github.com/DmitryKhilko/calculator_5/blob/9d3f6a473a99875f37687db5427889c8cd87eb4b/docs/requirements/business-context/product-brief.md) | 9d3f6a473a99875f37687db5427889c8cd87eb4b | b165d74a083b6eed8e98ea03e23e79f6f66c6424 |
| CB-06 | [calculator_6](https://github.com/DmitryKhilko/calculator_6/blob/06a09b0b30a1d40f6bd4d77073b0d3b46164610a/docs/requirements/business-context/product-brief.md) | 06a09b0b30a1d40f6bd4d77073b0d3b46164610a | bd1359c451db789837fde5815a6b196e923da78c |
