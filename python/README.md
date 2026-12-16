# Argus Python SDK

Install from an Argus source checkout with `python -m pip install ./python`.
The `argus flamegraph` and `argus topology` commands read trace files locally
and do not depend on SWI-Prolog.

`argus diagnose`, `argus bench`, `argus zoo`, and the `ArgusClient` SDK use
the native engine. The wheel does not contain the engine, tests, or incident
fixtures. Install SWI-Prolog, follow the engine build instructions in the
[repository README](https://github.com/Aneesh495/argus#readme), and set
`ARGUS_REPO_ROOT` to that checkout before using these commands from the installed
wheel.
