# The AWS side of one Hune pipeline: one function, started once a day, and no server.
#
#   EventBridge Scheduler -> Lambda -> the sources, Amazon Bedrock
#                              |  `-> SNS: the digest, and the alarms
#                              `-> S3: raw items, extractions, run reports, digests
#
# See docs/adr/0008-run-on-aws.md for what was left out, and why. It is applied by CodeBuild on each
# push to main, never by hand (docs/adr/0009-deploy-with-codebuild-on-main.md). The bucket of the
# state, the permissions boundary and the CodeBuild project are in bootstrap/.

data "aws_caller_identity" "current" {}

locals {
  name    = "hune-${var.subject}"
  account = data.aws_caller_identity.current.account_id
  profile = "arn:aws:bedrock:${var.region}:${local.account}:inference-profile/global.${var.model}"
}

# --- Storage ----------------------------------------------------------------------------------
# Everything Hune knows. Nothing is ever deleted: versions protect against a bad write, the
# function has no right to delete, and Terraform refuses to destroy the bucket.

resource "aws_s3_bucket" "data" {
  bucket_prefix = "${local.name}-"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "data" {
  bucket = aws_s3_bucket.data.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "data" {
  bucket = aws_s3_bucket.data.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyUnencryptedTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.data.arn, "${aws_s3_bucket.data.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# --- Mail ---------------------------------------------------------------------------------------

resource "aws_sns_topic" "mail" {
  name         = local.name
  display_name = "Hune ${var.subject}"
}

resource "aws_sns_topic_subscription" "mail" {
  topic_arn = aws_sns_topic.mail.arn
  protocol  = "email"
  endpoint  = var.email
}

# --- The function -------------------------------------------------------------------------------
# Its code is built by scripts/build-lambda.sh in build/lambda, without Docker.

data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/build/lambda"
  output_path = "${path.module}/build/lambda.zip"
}

resource "aws_cloudwatch_log_group" "run" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 90
}

resource "aws_iam_role" "run" {
  name                 = "${local.name}-run"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "run" {
  name = "run"
  role = aws_iam_role.run.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteItsLog"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.run.arn}:*"
      },
      {
        Sid      = "ReadAndWriteItsFiles" # no right to delete
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.data.arn}/*"
      },
      {
        Sid      = "ListItsFiles"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.data.arn
      },
      {
        Sid      = "SendTheDigest"
        Effect   = "Allow"
        Action   = "sns:Publish"
        Resource = aws_sns_topic.mail.arn
      },
      # One model, through its global inference profile, and nothing else: a stolen credential
      # cannot call a costlier model. The three statements are those of the Bedrock user guide,
      # "Global cross-Region inference" (read on 2026-12-23).
      {
        Sid       = "CallTheProfile"
        Effect    = "Allow"
        Action    = "bedrock:InvokeModel"
        Resource  = local.profile
        Condition = { StringEquals = { "aws:RequestedRegion" = var.region } }
      },
      {
        Sid      = "CallTheModelHere"
        Effect   = "Allow"
        Action   = "bedrock:InvokeModel"
        Resource = "arn:aws:bedrock:${var.region}::foundation-model/${var.model}"
        Condition = { StringEquals = {
          "aws:RequestedRegion"         = var.region
          "bedrock:InferenceProfileArn" = local.profile
        } }
      },
      {
        Sid      = "CallTheModelElsewhere"
        Effect   = "Allow"
        Action   = "bedrock:InvokeModel"
        Resource = "arn:aws:bedrock:::foundation-model/${var.model}"
        Condition = { StringEquals = {
          "aws:RequestedRegion"         = "unspecified"
          "bedrock:InferenceProfileArn" = local.profile
        } }
      },
    ]
  })
}

resource "aws_lambda_function" "run" {
  function_name    = local.name
  description      = "Hune: collects the sources of '${var.subject}' and writes the digest"
  role             = aws_iam_role.run.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "hune.aws.handler"
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  memory_size      = 512
  # One source asks for a minute between two calls. With the model, the ceiling of calls per
  # run keeps a first run, which extracts a month of text, within this time.
  timeout = 900

  environment {
    variables = {
      HUNE_PIPELINE  = var.pipeline
      HUNE_DATA_DIR  = "s3://${aws_s3_bucket.data.bucket}/${var.subject}"
      HUNE_CONTACT   = var.contact
      HUNE_TOPIC_ARN = aws_sns_topic.mail.arn
    }
  }

  depends_on = [aws_cloudwatch_log_group.run, aws_iam_role_policy.run]
}

# A failed run is not repeated blindly: the next day catches up.
resource "aws_lambda_function_event_invoke_config" "run" {
  function_name          = aws_lambda_function.run.function_name
  maximum_retry_attempts = 0
}

# --- Once a day ---------------------------------------------------------------------------------
# After the daily update of the community thread (06:00 to 07:30 UTC).

resource "aws_sqs_queue" "undelivered" {
  name                      = "${local.name}-undelivered"
  message_retention_seconds = 1209600 # 14 days
}

resource "aws_iam_role" "schedule" {
  name                 = "${local.name}-schedule"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
      Condition = { StringEquals = { "aws:SourceAccount" = local.account } }
    }]
  })
}

resource "aws_iam_role_policy" "schedule" {
  name = "start-the-run"
  role = aws_iam_role.schedule.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "lambda:InvokeFunction"
        Resource = aws_lambda_function.run.arn
      },
      {
        Effect   = "Allow"
        Action   = "sqs:SendMessage"
        Resource = aws_sqs_queue.undelivered.arn
      },
    ]
  })
}

resource "aws_scheduler_schedule" "daily" {
  name                         = "${local.name}-daily"
  description                  = "Hune: daily run of '${var.subject}'"
  schedule_expression          = "cron(7 8 * * ? *)"
  schedule_expression_timezone = "Etc/UTC"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.run.arn
    role_arn = aws_iam_role.schedule.arn

    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }

    dead_letter_config {
      arn = aws_sqs_queue.undelivered.arn
    }
  }
}

# --- Alarms -------------------------------------------------------------------------------------

resource "aws_cloudwatch_metric_alarm" "run_failed" {
  alarm_name          = "${local.name}-run-failed"
  alarm_description   = "The Hune run failed: read the log of the function."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.run.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.mail.arn]
}

resource "aws_cloudwatch_metric_alarm" "no_run" {
  alarm_name          = "${local.name}-no-run"
  alarm_description   = "No Hune run for a day: evidence that expires is being lost."
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  dimensions          = { FunctionName = aws_lambda_function.run.function_name }
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.mail.arn]
}

# --- Budget, on request -------------------------------------------------------------------------

resource "aws_budgets_budget" "account" {
  count        = var.budget_usd == null ? 0 : 1
  name         = local.name
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.email]
  }
}
