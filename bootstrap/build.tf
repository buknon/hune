# The deployment: a CodeBuild project that runs scripts/check.sh, then applies infra/. It starts on a
# push to the main branch and on nothing else (ADR 0009).

# Authorised by a person, once, in the console: until then the connection is "pending" and the
# project cannot read the repository (README.md, step 2).
resource "aws_codeconnections_connection" "github" {
  name          = "hune-github"
  provider_type = "GitHub"
}

locals {
  # What infra/ is told, as TF_VAR_* variables. None is a secret: the values are typed at the
  # `apply` of this folder, kept in its state, and never committed.
  deploy_variables = merge(
    {
      TF_VAR_contact                  = var.contact
      TF_VAR_email                    = var.email
      TF_VAR_subject                  = var.subject
      TF_VAR_region                   = var.region
      TF_VAR_permissions_boundary_arn = aws_iam_policy.boundary.arn
      TF_STATE_BUCKET                 = aws_s3_bucket.state.bucket
    },
    var.budget_usd == null ? {} : { TF_VAR_budget_usd = tostring(var.budget_usd) },
  )
}

resource "aws_codebuild_project" "deploy" {
  name                   = local.name
  description            = "Hune: checks, then applies infra/ on each push to main"
  service_role           = aws_iam_role.deploy.arn
  depends_on             = [aws_iam_role_policy.deploy] # CodeBuild checks the role may use the connection when it creates the project
  build_timeout          = 30
  concurrent_build_limit = 1 # two applies at once would only wait for the lock

  source {
    type            = "GITHUB"
    location        = "https://github.com/${var.repository}.git"
    git_clone_depth = 1
    buildspec       = "buildspec.yml"

    auth {
      type     = "CODECONNECTIONS"
      resource = aws_codeconnections_connection.github.arn
    }
  }

  environment {
    type         = "LINUX_CONTAINER"
    compute_type = "BUILD_GENERAL1_SMALL"
    image        = "aws/codebuild/amazonlinux-x86_64-standard:6.0"

    dynamic "environment_variable" {
      for_each = local.deploy_variables
      content {
        name  = environment_variable.key
        value = environment_variable.value
        type  = "PLAINTEXT"
      }
    }
  }

  artifacts {
    type = "NO_ARTIFACTS"
  }

  logs_config {
    cloudwatch_logs {
      group_name = aws_cloudwatch_log_group.deploy.name
    }
  }
}

# Pushes to the main branch by the listed people, and nothing else: no pull request, no other branch,
# no tag. The repository is public, so a build started by anyone's pull request would run their code
# with the rights of this role. The actor filter holds if the protection of main is lost.
resource "aws_codebuild_webhook" "push" {
  project_name = aws_codebuild_project.deploy.name
  build_type   = "BUILD"

  filter_group {
    filter {
      type    = "EVENT"
      pattern = "PUSH"
    }
    filter {
      type    = "HEAD_REF"
      pattern = "^refs/heads/main$"
    }
    filter {
      type    = "ACTOR_ACCOUNT_ID"
      pattern = "^(${join("|", var.github_actor_ids)})$"
    }
  }
}
