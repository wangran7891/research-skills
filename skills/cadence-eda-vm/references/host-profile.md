# Private host profile template

Maintain actual host-specific settings only in an authorized private profile (project documentation or approved local config). This schema deliberately has no identifiers, credentials, network addresses, absolute paths or license data. Record real observed values and dates; if unknown mark UNKNOWN. Do not publish profiles or keys.

|Field|Verified value and source|
|---|---|
|Authorized host and current CPU/RAM / verification date|[observed current hardware]| 
|Hypervisor, VM name, actual VMX/config reference or connected guest|[confirmed local inventory]| 
|Guest OS/tool executable and version|[observed guest / tool metadata]| 
|Trusted host identity and address discovery method|[authorized profile/dynamic lease; no credential content]| 
|Transport and authentication mechanism|[refer to approved key/agent; do not record secret values]| 
|Confirmed guest CPU/RAM, temporary storage and durable work location|[actual available capacity]| 
|Concurrent job/thread/license caps and queue owner|[shared policy; choose strictest]| 
|Authorized model, geometry applicability and local input reference|[private, read-only]| 
|Current user simulation/operation restrictions|[enabled, paused, approved scope]| 
|Output/work/archive boundary and safe cleanup policy|[project-specific, selective promotion]| 

If the host/VM changed, resolve from actual inventory and verify identity before connection. Never resume a simulation pause based on this template. If access fails or VM path is absent, report specific unresolved evidence; do not assume the guest is missing everywhere.
