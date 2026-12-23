terraform {
  required_version = ">= 1.9"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }

  # The state is kept next to these files. For a shared or lasting deployment, move it to an S3
  # backend: https://developer.hashicorp.com/terraform/language/backend/s3
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      project = "hune"
      subject = var.subject
    }
  }
}
