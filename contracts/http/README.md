# Reef HTTP contracts

RUG-229 will define the supported native HTTP surface, provider validation,
Swift consumer fixtures and compatibility policy here. There is no approved
OpenAPI document yet: do not infer native authentication from browser cookies.

Use synthetic fixtures only. Test server changes against supported older native
clients. Server authorization and account storage remain authoritative. Changes
to this directory must select both server and native consumer checks once added.
