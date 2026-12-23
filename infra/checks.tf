# The checks of scripts/check.sh, run by CodeBuild on each push to the main branch.
#
# Two steps, because AWS must be authorised on GitHub by a person:
#   1. apply: the connection is created, pending
#   2. authorise it in the console (Developer Tools > Settings > Connections), then apply again
#      with checks_enabled = true

resource "aws_codeconnections_connection" "github" {
  name          = "hune-github"
  provider_type = "GitHub"
}

resource "aws_cloudwatch_log_group" "checks" {
  count             = var.checks_enabled ? 1 : 0
  name              = "/aws/codebuild/hune-checks"
  retention_in_days = 30
}

resource "aws_iam_role" "checks" {
  count = var.checks_enabled ? 1 : 0
  name  = "hune-checks"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "codebuild.amazonaws.com" }
    }]
  })
}

# The build reads the repository and writes its log. It can reach nothing else in the account.
resource "aws_iam_role_policy" "checks" {
  count = var.checks_enabled ? 1 : 0
  name  = "checks"
  role  = aws_iam_role.checks[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.checks[0].arn}:*"
      },
      {
        Effect = "Allow"
        Action = [
          "codeconnections:GetConnection",
          "codeconnections:GetConnectionToken",
          "codeconnections:UseConnection",
        ]
        Resource = aws_codeconnections_connection.github.arn
      },
    ]
  })
}

resource "aws_codebuild_project" "checks" {
  count                  = var.checks_enabled ? 1 : 0
  name                   = "hune-checks"
  description            = "Hune: ruff, pyright, tests, known vulnerabilities, terraform validate"
  service_role           = aws_iam_role.checks[0].arn
  build_timeout          = 15
  concurrent_build_limit = 1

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
  }

  artifacts {
    type = "NO_ARTIFACTS"
  }

  logs_config {
    cloudwatch_logs {
      group_name = aws_cloudwatch_log_group.checks[0].name
    }
  }

  depends_on = [aws_iam_role_policy.checks]
}

# Pushes to the main branch only. Pull requests are left out on purpose: on a public repository
# they would let anyone run code in this account.
resource "aws_codebuild_webhook" "push" {
  count        = var.checks_enabled ? 1 : 0
  project_name = aws_codebuild_project.checks[0].name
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
  }
}
