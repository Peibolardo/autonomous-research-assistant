from pydantic import BaseModel

'''
Represent the extracted page with its source URL, Markdown text, and a flag
indicating whether the text was cut at the tool's length limit.
'''
class WebFetchResult(BaseModel):

    url: str
    content: str
    truncated: bool = False