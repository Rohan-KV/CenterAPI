from dataclasses import dataclass


@dataclass(slots=True)
class ApiEntry:
    id: int
    name: str
    endpoint: str
    api_key: str
