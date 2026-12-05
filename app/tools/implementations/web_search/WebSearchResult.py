from pydantic import BaseModel

'''
Represent the source information returned for one Tavily search result.
'''
class WebSearchResult(BaseModel):

    title: str
    url: str
    snippet: str