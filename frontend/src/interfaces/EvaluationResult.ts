export default interface EvaluationResult {
    passed: boolean
    score: number
    feedback: string
    missing_requirements: string[]
    unsupported_claims: string[]
}
