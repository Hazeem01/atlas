# ADR-001: Initial Architecture

## Status

Proposed

## Decision

Atlas will initially use a modular monolith architecture.

The initial application will separate the following domains:

- Web application
- API
- Background workers
- Quantitative engine
- Machine learning engine
- Research/AI engine

PostgreSQL will act as the primary relational datastore.

Redis may be used for caching and background job coordination.

The system will be deployed using the existing Railway
infrastructure where practical.

The frontend will initially be web-only.

## Rationale

A modular monolith allows Atlas to maintain strong domain
boundaries without introducing the operational complexity
of microservices prematurely.

Services can be extracted later if justified by:

- scale
- reliability
- independent deployment requirements
- computational requirements
- security boundaries

## Consequences

Positive:

- Faster development
- Lower infrastructure cost
- Easier local development
- Easier AI-assisted development
- Lower operational complexity

Negative:

- Some components may eventually need extraction
- Strong internal boundaries must be maintained