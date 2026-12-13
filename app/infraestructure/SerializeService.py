from pydantic import BaseModel

from app.dto.events.ExecutionEventType import ExecutionEventType

'''
Service with the objective to serialize the information of each event to send it through AsyncInterator[str]
event -> represents our DTO passed depending on the event
event_type -> The enum created to restrict our Stream Events
'''
class SerializeService:

    def serialize_event(
    self,
    event: BaseModel,
    event_type: ExecutionEventType
    ) -> str:

        return (
            f"event: {event_type.value}\n"
            f"data: {event.model_dump_json()}\n\n"
        )