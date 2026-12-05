from pydantic import Field, HttpUrl, field_validator

from app.tools.base.ToolParameters import ToolParameters

'''
Define the single URL required by web_fetch. Validate its HTTP or HTTPS syntax
before passing it to Tavily.
'''
class WebFetchParameters(ToolParameters):

    url: str = Field(
        description=(
            "The public HTTP or HTTPS URL of the web page "
            "to retrieve and extract content from."
        ),
        min_length=1,
        max_length=2048,
    )

    '''
    Validate the URL without replacing the original string with a normalized URL.
    '''
    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        HttpUrl(value)
        return value