# contact, email, budget_usd and github_actor_ids are typed at the `apply`, never committed: the
# repository is public.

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

  # It is written into IAM patterns: a wildcard, or a word that names something else in this
  # account (the state bucket, the roles of the deployment), would widen them.
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,19}$", var.subject))
    error_message = "The subject is 2 to 20 characters: lower-case letters and digits, starting with a letter."
  }

  validation {
    condition     = !contains(["tfstate", "deploy", "boundary", "github", "bootstrap", "admin", "run", "schedule"], var.subject)
    error_message = "This subject would make hune-<subject>-* match something that is not the stack."
  }
}

variable "region" {
  description = "Where everything runs (ADR 0008). The deployment is refused in any other region."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.region))
    error_message = "Give a region name such as us-east-1."
  }
}

variable "repository" {
  description = "GitHub repository whose main branch is deployed, as owner/name."
  type        = string
  default     = "buknon/hune"

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.repository))
    error_message = "Give the repository as owner/name."
  }
}

variable "github_actor_ids" {
  description = "Numeric GitHub ids of the people whose push to main may start a deployment (gh api users/<login> --jq .id). A push by anyone else starts nothing, even if the protection of main is lost."
  type        = list(string)

  validation {
    condition     = length(var.github_actor_ids) >= 1 && alltrue([for id in var.github_actor_ids : can(regex("^[0-9]+$", id))])
    error_message = "Give at least one GitHub id, made of digits only."
  }
}
