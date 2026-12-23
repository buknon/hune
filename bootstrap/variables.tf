# contact, email and budget_usd are typed at the `apply`, never committed: the repository is public.

variable "contact" {
  description = "Address sent to the sources in the User-Agent header. Handed to the deployment as TF_VAR_contact."
  type        = string
}

variable "email" {
  description = "Receives the digest and the alarms. Handed to the deployment as TF_VAR_email."
  type        = string
}

variable "budget_usd" {
  description = "Monthly budget of the whole account, with a mail at 80 %. Handed to the deployment as TF_VAR_budget_usd. Leave null for no budget."
  type        = number
  default     = null
}

variable "subject" {
  description = "What the pipeline follows. The deployment may only touch resources named hune-<subject>-*."
  type        = string
  default     = "starship"
}

variable "region" {
  description = "Where everything runs (ADR 0008). The deployment is refused in any other region."
  type        = string
  default     = "us-east-1"
}

variable "repository" {
  description = "GitHub repository whose main branch is deployed, as owner/name."
  type        = string
  default     = "buknon/hune"
}
