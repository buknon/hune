terraform {
  required_version = ">= 1.11"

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

  # The state lives in the bucket of bootstrap/. The bucket and the region are not written here: the
  # deployment gives them with -backend-config (buildspec.yml), and so does a person who needs to
  # read the state: terraform init -backend-config="bucket=..." -backend-config="key=infra/terraform.tfstate"
  # -backend-config="region=...". Nobody applies this folder by hand: CodeBuild does, on main.
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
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
