# Atlas Engineering Rules

## Project

Atlas is an AI-powered market intelligence and portfolio
decision-support platform focused initially on US equities
and ETFs.

## Core principle

Atlas must be evidence-driven, testable, explainable and
risk-aware.

The system must never claim certainty about future market
movements.

## Architecture principles

1. Prefer simple architecture over unnecessary complexity.
2. Start as a modular monolith where practical.
3. Do not introduce microservices without a demonstrated need.
4. Keep deterministic calculations outside LLMs.
5. Separate data ingestion, quantitative analysis, ML,
   AI reasoning, risk and application logic.
6. Never introduce look-ahead bias into financial models.
7. Preserve raw financial data.
8. Every prediction must be traceable to its model version,
   inputs and timestamp.
9. Every recommendation must eventually have an outcome.
10. Never hard-code secrets or credentials.

## AI principles

LLMs are responsible primarily for reasoning,
research, summarisation and interpretation.

LLMs must not be relied upon for deterministic numerical
calculations that can be performed by software.

AI-generated investment recommendations must include
uncertainty and supporting evidence.

## Financial modelling

All predictive models must have:

- Defined target
- Defined prediction horizon
- Training methodology
- Validation methodology
- Out-of-sample evaluation
- Baseline comparison
- Model version
- Performance metrics

Backtests must account for:

- Look-ahead bias
- Survivorship bias
- Transaction costs
- Slippage where applicable
- Data availability at the time
- Corporate actions

## Security

Never:

- Commit API keys
- Commit credentials
- Expose secrets in logs
- Store sensitive credentials in source code
- Assume frontend validation is sufficient

## Code quality

Every production feature should include appropriate tests.

Prefer:

- Small modules
- Explicit interfaces
- Strong typing
- Clear naming
- Documentation for non-obvious financial logic

Avoid:

- Premature abstractions
- Unnecessary dependencies
- Large monolithic functions
- Duplicate business logic

## Development process

Do not implement a feature until its requirements
and acceptance criteria are defined.

Before merging:

1. Implementation
2. Tests
3. Review
4. Security check where applicable
5. Documentation update where applicable

## Human approval

Important architectural, financial-model and production
decisions require human approval.

AI agents are implementation and research assistants,
not autonomous product owners.