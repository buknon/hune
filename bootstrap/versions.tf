terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # The state starts on the disk of the person who applies this folder, then moves to the bucket it
  # creates: see README.md, and backend.tf.example for the block to use.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      project = "hune"
      layer   = "bootstrap"
    }
  }
}
