---
id: 01a2a92e-0d70-7104-982f-49af2f55d99c
title: "sdlc-platform"
type: overview
status: null
summary: >-
  Обзор назначения платформы, границ первого MVP и ключевых документов. Читать при первом знакомстве с проектом.
---

# sdlc-platform

Методологически управляемая, ориентированная на локальные большие языковые модели (LLM) и независимая от
конкретных LLM и поставщиков инструментов платформа автоматизации создания, сопровождения, развития и
модернизации программных продуктов на основе утверждённых требований и проверяемых артефактов

Первоначальный класс продуктов — адаптивные веб-приложения. Верхнеуровневая цель — организационная
независимость, включая снижение кадровых и технологических рисков.

**Первый MVP — анализ бизнес-брифа продукта** (Product Brief Input Quality Gate): основные формальные
проверки Python-скриптами, одна содержательная проверка локальной LLM через Ollama и JSON-отчёт.
Генерация требований и остальных артефактов — последующие инкременты.

Методология редакции 0.2 согласована владельцем проекта 24 декабря 2026 года. Целевые возможности
не являются перечнем уже реализованной функциональности.

- [Видение, принципы и границы](docs/requirements/business-context/vision-and-scope.md).
- [Реестр стратегических рисков](docs/requirements/business-context/risk-register.md).
- [Методология SDLC и дорожная карта](docs/requirements/business-context/sdlc-methodology.md).
- [Целевой жизненный цикл продукта](docs/requirements/business-context/product-lifecycle-workflow.md).
- [Каталог функциональных возможностей платформы](docs/requirements/business-context/feature-catalog.md).
- [Спецификация PBIQG](docs/requirements/features/f-sdlc-pbiqg/product-brief-input-quality-gate.md).
- [Состояние реализации](docs/requirements/business-context/implementation-status.md).
- [Порядок разработки](docs/requirements/business-context/development-workflow.md) и [правила ИИ-агентов](AGENTS.md).
