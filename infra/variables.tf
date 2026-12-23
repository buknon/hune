variable "contact" {
  description = "Address sent to the sources in the User-Agent header, so that they can reach you."
  type        = string
}

variable "email" {
  description = "Receives the digest and the alarms. SNS asks this address to confirm."
  type        = string
}

variable "pipeline" {
  description = "Pipeline file inside the function: pipelines/live.yaml (rules) or pipelines/live-bedrock.yaml (model)."
  type        = string
  default     = "pipelines/live.yaml"
}

variable "subject" {
  description = "What the pipeline follows. Names the resources and the folder in the bucket."
  type        = string
  default     = "starship"
}

variable "region" {
  description = "Where everything runs, and where the global inference profile is called from (ADR 0008)."
  type        = string
  default     = "us-east-1"
}

variable "model" {
  description = "The only model the function may call, through its global inference profile."
  type        = string
  default     = "anthropic.claude-haiku-5-5"
}

variable "budget_usd" {
  description = "Monthly budget of the whole account, with a mail at 80 %. Use it in a dedicated account."
  type        = number
  default     = null
}

variable "repository" {
  description = "GitHub repository checked by CodeBuild, as owner/name."
  type        = string
  default     = "buknon/hune"
}

variable "checks_enabled" {
  description = "Create the CodeBuild project. Set it to true once the GitHub connection is authorised in the console."
  type        = bool
  default     = false
}
