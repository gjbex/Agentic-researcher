# Test layout

Tests are added with the implementation milestone they validate:

- `unit/` covers domain models, lifecycle rules, configuration, and validation;
- `contract/` covers adapter implementations against shared behavior;
- `integration/` covers real local tools such as Git and DVC;
- `e2e/` covers equivalent CLI and MCP workflows through the tiny study.

Only `unit/` exists because domain-model behavior is the only implemented and
testable milestone so far.
