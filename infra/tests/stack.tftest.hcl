# What the stack would create, checked without an AWS account: both providers are mocked, so
# `apply` creates nothing. Run with `terraform test` from the infra folder.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }

  # The provider checks the shape of each ARN it is given, even when it is mocked.
  mock_resource "aws_s3_bucket" {
    defaults = {
      arn    = "arn:aws:s3:::hune-starship-test"
      bucket = "hune-starship-test"
    }
  }
  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:123456789012:hune-starship"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/hune-test"
    }
  }
  mock_resource "aws_lambda_function" {
    defaults = {
      arn = "arn:aws:lambda:us-east-1:123456789012:function:hune-starship"
    }
  }
  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:us-east-1:123456789012:hune-starship-undelivered"
    }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:123456789012:log-group:hune-test"
    }
  }
  mock_resource "aws_codeconnections_connection" {
    defaults = {
      arn = "arn:aws:codeconnections:us-east-1:123456789012:connection/test"
    }
  }
}

mock_provider "archive" {}

variables {
  contact = "me@example.org"
  email   = "me@example.org"
}

run "the_function_is_told_where_everything_is" {
  command = apply

  assert {
    condition = (
      aws_lambda_function.run.handler == "hune.aws.handler"
      && aws_lambda_function.run.runtime == "python3.13"
      && aws_lambda_function.run.architectures == tolist(["arm64"])
      && aws_lambda_function.run.timeout == 900
    )
    error_message = "The function must run hune.aws.handler on Python 3.13, ARM, for 15 minutes at most."
  }

  assert {
    condition = (
      aws_lambda_function.run.environment[0].variables.HUNE_PIPELINE == "pipelines/live.yaml"
      && aws_lambda_function.run.environment[0].variables.HUNE_CONTACT == "me@example.org"
      && endswith(aws_lambda_function.run.environment[0].variables.HUNE_DATA_DIR, "/starship")
      && startswith(aws_lambda_function.run.environment[0].variables.HUNE_DATA_DIR, "s3://")
      && aws_lambda_function.run.environment[0].variables.HUNE_TOPIC_ARN == aws_sns_topic.mail.arn
    )
    error_message = "The function must receive its pipeline, its contact, its S3 address and its topic."
  }

  assert {
    condition     = aws_lambda_function_event_invoke_config.run.maximum_retry_attempts == 0
    error_message = "A failed run must not be repeated blindly."
  }
}

run "it_runs_once_a_day_and_keeps_what_could_not_be_delivered" {
  command = apply

  assert {
    condition = (
      aws_scheduler_schedule.daily.schedule_expression == "cron(7 8 * * ? *)"
      && aws_scheduler_schedule.daily.schedule_expression_timezone == "Etc/UTC"
      && aws_scheduler_schedule.daily.flexible_time_window[0].mode == "OFF"
    )
    error_message = "The run must start every day at 08:07 UTC, on time."
  }

  assert {
    condition = (
      aws_scheduler_schedule.daily.target[0].arn == aws_lambda_function.run.arn
      && aws_scheduler_schedule.daily.target[0].retry_policy[0].maximum_retry_attempts == 2
      && aws_scheduler_schedule.daily.target[0].dead_letter_config[0].arn == aws_sqs_queue.undelivered.arn
    )
    error_message = "The schedule must start the function, retry twice, then keep the event in the queue."
  }
}

run "the_data_is_private_and_versioned" {
  command = apply

  assert {
    condition     = aws_s3_bucket_versioning.data.versioning_configuration[0].status == "Enabled"
    error_message = "The bucket must keep the versions of its objects."
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.data.block_public_acls
      && aws_s3_bucket_public_access_block.data.block_public_policy
      && aws_s3_bucket_public_access_block.data.ignore_public_acls
      && aws_s3_bucket_public_access_block.data.restrict_public_buckets
    )
    error_message = "The bucket must refuse every public access."
  }
}

run "the_function_can_write_but_never_delete" {
  command = apply

  assert {
    condition = length([
      for action in flatten([for s in jsondecode(aws_iam_role_policy.run.policy).Statement : s.Action]) :
      action if strcontains(action, "Delete") || strcontains(action, "*")
    ]) == 0
    error_message = "The function must have no right to delete, and no wildcard action."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.run.policy).Statement : s.Action
      ])) == toset([
      "logs:CreateLogStream", "logs:PutLogEvents", "s3:GetObject", "s3:PutObject", "s3:ListBucket",
      "sns:Publish", "bedrock:InvokeModel",
    ])
    error_message = "The function must have exactly the rights it uses."
  }
}

run "the_function_can_call_one_model_through_one_profile" {
  command = apply

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.run.policy).Statement :
      s.Resource if s.Action == "bedrock:InvokeModel"
      ] == [
      "arn:aws:bedrock:us-east-1:123456789012:inference-profile/global.anthropic.claude-haiku-5-5",
      "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-haiku-5-5",
      "arn:aws:bedrock:::foundation-model/anthropic.claude-haiku-5-5",
    ]
    error_message = "The function must only reach Claude Haiku 5.5, through its global profile."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.run.policy).Statement :
      s.Condition.StringEquals["aws:RequestedRegion"] if s.Action == "bedrock:InvokeModel"
    ] == ["us-east-1", "us-east-1", "unspecified"]
    error_message = "Each call of the model must be tied to its region, as the Bedrock user guide asks."
  }
}

run "a_failure_and_a_missing_run_both_send_a_mail" {
  command = apply

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.run_failed.metric_name == "Errors"
      && aws_cloudwatch_metric_alarm.run_failed.treat_missing_data == "notBreaching"
      && aws_cloudwatch_metric_alarm.run_failed.alarm_actions == toset([aws_sns_topic.mail.arn])
    )
    error_message = "A failed run must send a mail."
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.no_run.metric_name == "Invocations"
      && aws_cloudwatch_metric_alarm.no_run.period == 86400
      && aws_cloudwatch_metric_alarm.no_run.treat_missing_data == "breaching"
      && aws_cloudwatch_metric_alarm.no_run.alarm_actions == toset([aws_sns_topic.mail.arn])
    )
    error_message = "A day without a run must send a mail, even when the function reports nothing."
  }

  assert {
    condition     = aws_sns_topic_subscription.mail.protocol == "email" && aws_sns_topic_subscription.mail.endpoint == "me@example.org"
    error_message = "The digest and the alarms must go to the given address."
  }
}

run "nothing_optional_is_created_by_default" {
  command = apply

  assert {
    condition     = length(aws_budgets_budget.account) == 0
    error_message = "The budget covers the whole account: it must be asked for."
  }

  assert {
    condition     = length(aws_codebuild_project.checks) == 0 && length(aws_codebuild_webhook.push) == 0
    error_message = "The checks must wait for the GitHub connection to be authorised."
  }
}

run "a_budget_is_added_on_request" {
  command = apply

  variables {
    budget_usd = 5
  }

  assert {
    condition = (
      aws_budgets_budget.account[0].limit_amount == "5"
      && aws_budgets_budget.account[0].time_unit == "MONTHLY"
      && length(aws_budgets_budget.account[0].notification) == 2
    )
    error_message = "The budget must be monthly, of the given amount, with two notifications."
  }
}

run "the_checks_build_pushes_to_main_and_reach_nothing_else" {
  command = apply

  variables {
    checks_enabled = true
  }

  assert {
    condition = (
      aws_codebuild_project.checks[0].source[0].location == "https://github.com/buknon/hune.git"
      && aws_codebuild_project.checks[0].source[0].auth[0].type == "CODECONNECTIONS"
      && aws_codebuild_project.checks[0].concurrent_build_limit == 1
    )
    error_message = "The checks must build the GitHub repository through the connection, one build at a time."
  }

  assert {
    condition = toset([
      for f in one(aws_codebuild_webhook.push[0].filter_group).filter : "${f.type}=${f.pattern}"
    ]) == toset(["EVENT=PUSH", "HEAD_REF=^refs/heads/main$"])
    error_message = "Only pushes to the main branch may start a build: no pull request on a public repository."
  }

  assert {
    condition = alltrue([
      for action in flatten([for s in jsondecode(aws_iam_role_policy.checks[0].policy).Statement : s.Action]) :
      startswith(action, "logs:") || startswith(action, "codeconnections:")
    ])
    error_message = "The build must only write its log and read the repository."
  }
}
