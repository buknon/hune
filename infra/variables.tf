variable "contact" {
  description = "Address sent to the sources in the User-Agent header, so that they can reach you."
  type        = string
}

variable "email" {
  description = "Receives the digest and the alarms. SNS asks this address to confirm."
  type        = string
}

variable "pipeline" {
  description = "Pipeline file inside the function: pipelines/live-bedrock.yaml (extraction by a model, the default since ADR 0010) or pipelines/live.yaml (rules, no model, the fallback)."
  type        = string
  default     = "pipelines/live-bedrock.yaml"
}

variable "subject" {
  description = "What the pipeline follows. Names the resources and the folder in the bucket."
  type        = string
  default     = "starship"
}

variable "region" {
  description = "Where everything runs, and where the US inference profile is called from (ADR 0008). The profile also routes to us-west-1, but that region is not a place to call it from here: it stays out until it is checked (ADR 0010)."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = contains(["us-east-1", "us-east-2", "us-west-2"], var.region)
    error_message = "The US inference profile of the model can only be called from us-east-1, us-east-2 or us-west-2."
  }
}

variable "model" {
  description = "The only model the function may call, through its US inference profile. The model id without the `us.` prefix, as `aws bedrock list-foundation-models` gives it."
  type        = string
  default     = "amazon.ergo-1.0"

  validation {
    condition     = can(regex("^[a-z0-9-]+\\.[a-z0-9][a-z0-9.-]*(:[0-9]+)?$", var.model)) && !can(regex("^(us|us-gov|eu|apac|jp|au|ca|global)\\.", var.model))
    error_message = "Give a Bedrock model id such as amazon.ergo-1.0, without a geographic prefix of the profile (us., eu., jp., us-gov. ...), and without any * or ARN."
  }
}

variable "model_regions" {
  description = "The regions the US inference profile of the model routes to: the function may call the model in each of them. Check with `aws bedrock get-inference-profile`."
  type        = list(string)
  # shortcut: written by hand, re-check it when the model changes or AWS changes the profile.
  default = ["us-east-1", "us-east-2", "us-west-1", "us-west-2"] # Ergo-1.0

  validation {
    condition     = length(var.model_regions) > 0 && alltrue([for r in var.model_regions : contains(["us-east-1", "us-east-2", "us-west-1", "us-west-2"], r)])
    error_message = "A US inference profile only routes to us-east-1, us-east-2, us-west-1 or us-west-2, all allowed by the region-deny SCP."
  }

  validation {
    condition     = length(distinct(var.model_regions)) == length(var.model_regions)
    error_message = "Each region of the profile is listed once."
  }

  validation {
    condition     = contains(var.model_regions, var.region)
    error_message = "The region the function calls the profile from must be one of the regions of the profile."
  }
}

variable "budget_usd" {
  description = "Monthly budget of the whole account, with a mail at 80 %. Use it in a dedicated account."
  type        = number
  default     = null
}

variable "permissions_boundary_arn" {
  description = "Policy that caps every role created here. It comes from bootstrap/, and the deployment cannot create a role without it."
  type        = string

  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:policy/hune-", var.permissions_boundary_arn))
    error_message = "Give the ARN of the hune-* boundary policy created by bootstrap/."
  }
}
