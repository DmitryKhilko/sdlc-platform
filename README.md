# sdlc-platform

Независимая, ориентированная на локальные LLM платформа управляемой генерации ПО: от бизнес-замысла и требований
до Gherkin-критериев приёмки, документации, кода и автотестов. Первоначальный класс продуктов — адаптивные
веб-приложения.

**Первый MVP — только анализ бизнес-брифа продукта** (Product Brief Input Quality Gate): основные формальные
проверки Python, одна содержательная проверка локальной LLM через Ollama и JSON-отчёт. Генерация требований
и остальных артефактов — последующие инкременты.

- [Видение, принципы и границы](docs/project/vision-and-scope.md).
- [Методология SDLC и дорожная карта](docs/methodology/sdlc-methodology.md).
- [Спецификация PBIQG](docs/methodology/product-brief-input-quality-gate.md).
- [Состояние реализации](docs/project/implementation-status.md).
- [Порядок разработки](docs/project/development-workflow.md) и [правила ИИ-агентов](AGENTS.md).
