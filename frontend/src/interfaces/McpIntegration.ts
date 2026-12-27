export interface McpServer {
    name: string
    description: string
    url: string
    enabled: boolean
    requires_auth: boolean
    has_credentials: boolean
    available: boolean
}

export interface McpRemoteTool {
    name: string
    description: string | null
    input_schema: Record<string, unknown>
}

export interface McpConnectionTest {
    success: boolean
}
