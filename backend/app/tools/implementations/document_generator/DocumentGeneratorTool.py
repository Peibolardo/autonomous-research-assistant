from pathlib import Path
from uuid import uuid4

from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolExecutionError,
)
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.document_generator.DocumentGeneratorParameters import (
    DocumentGeneratorParameters,
)
from app.tools.implementations.document_generator.DocumentGeneratorResult import (
    DocumentGeneratorResult,
)

"""
Save supplied Markdown content as a local research document and return its
metadata. The report can contain sources collected by upstream tools.
"""
class DocumentGeneratorTool(BaseTool[DocumentGeneratorParameters]):
    name = "document_generation"

    description = (
        "Create a Markdown document containing research findings. "
        "Use this tool when the research is complete and a structured "
        "report needs to be saved. "
        "Provide a descriptive title and the complete report content "
        "in Markdown format, including relevant source references. "
        "Returns metadata about the generated document."
    )

    parameters = DocumentGeneratorParameters

    supports_concurrency = False

    STORAGE_DIR = Path(__file__).resolve().parents[3] / "storage"

    """
    Choose the output directory. Default to the application's storage folder
    when the caller provides no path.
    """
    def __init__(
        self,
        storage_path: Path | None = None,
    ) -> None:
        super().__init__()
        self.storage_path = storage_path if storage_path is not None else self.STORAGE_DIR

    """
    Write the Markdown as UTF-8 to a new file named with a generated ID.
    Return the ID, title, filename, and size in bytes as JSON. Translate
    filesystem errors into ToolExecutionError for the executor to handle.
    """
    async def execute(
        self,
        arguments: DocumentGeneratorParameters,
    ) -> str:
        document_id = str(uuid4())
        filename = f"{document_id}.md"

        try:
            self.storage_path.mkdir(
                parents=True,
                exist_ok=True,
            )

            file_path = self.storage_path / filename

            with file_path.open("x", encoding="utf-8") as file:
                file.write(arguments.content)

            result = DocumentGeneratorResult(
                document_id=document_id,
                title=arguments.title,
                filename=filename,
                size_bytes=file_path.stat().st_size,
            )

            return result.model_dump_json()

        except OSError as exc:
            raise ToolExecutionError("Unable to generate the research document.") from exc
