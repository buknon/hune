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
}

mock_provider "archive" {}

variables {
  contact = "me@example.org"
  email   = "me@example.org"

  permissions_boundary_arn = "arn:aws:iam::123456789012:policy/hune-boundary"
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
      aws_lambda_function.run.environment[0].variables.HUNE_PIPELINE == "pipelines/live-bedrock.yaml"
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

run "the_rules_pipeline_can_still_be_chosen" {
  command = apply

  variables {
    pipeline = "pipelines/live.yaml"
  }

  assert {
    condition     = aws_lambda_function.run.environment[0].variables.HUNE_PIPELINE == "pipelines/live.yaml"
    error_message = "Setting the pipeline back to the rules file must reach the function."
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
      "arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.amazon.ergo-1.0",
      [
        "arn:aws:bedrock:us-east-1::foundation-model/amazon.ergo-1.0",
        "arn:aws:bedrock:us-east-2::foundation-model/amazon.ergo-1.0",
        "arn:aws:bedrock:us-west-1::foundation-model/amazon.ergo-1.0",
        "arn:aws:bedrock:us-west-2::foundation-model/amazon.ergo-1.0",
      ],
    ]
    error_message = "The function must only reach Amazon Ergo-1.0, through its US profile and the four regions of it."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.run.policy).Statement :
      try(s.Condition.StringEquals["aws:RequestedRegion"], "") if s.Action == "bedrock:InvokeModel"
    ] == ["us-east-1", ""]
    error_message = "The call of the profile must be tied to its region, and the model statement to the profile."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.run.policy).Statement :
      s.Condition.StringEquals["bedrock:InferenceProfileArn"] if s.Action == "bedrock:InvokeModel" && s.Sid == "CallTheModelInTheProfile"
    ] == ["arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.amazon.ergo-1.0"]
    error_message = "The model must only be reachable through this profile."
  }
}

run "the_region_must_be_one_of_the_profile" {
  command = plan

  variables {
    region = "eu-west-1"
  }

  expect_failures = [var.region]
}

run "the_regions_of_the_profile_are_checked" {
  command = plan

  variables {
    model_regions = ["us-east-1", "eu-west-1"]
  }

  expect_failures = [var.model_regions]
}

run "the_region_of_the_call_is_one_of_the_regions_of_the_profile" {
  command = plan

  variables {
    model_regions = ["us-east-2", "us-west-2"]
  }

  expect_failures = [var.model_regions]
}

run "the_regions_of_the_profile_are_not_empty" {
  command = plan

  variables {
    model_regions = []
  }

  expect_failures = [var.model_regions]
}

run "the_regions_of_the_profile_are_listed_once" {
  command = plan

  variables {
    model_regions = ["us-east-1", "us-east-1", "us-west-2"]
  }

  expect_failures = [var.model_regions]
}

run "the_model_is_a_bedrock_model_id" {
  command = plan

  variables {
    model = "us.amazon.ergo-1.0"
  }

  expect_failures = [var.model]
}

run "no_geographic_prefix_of_a_profile_is_accepted" {
  command = plan

  variables {
    model = "jp.amazon.ergo-1.0"
  }

  expect_failures = [var.model]
}

run "the_us_gov_prefix_is_refused_too" {
  command = plan

  variables {
    model = "us-gov.anthropic.claude-haiku-4-5-20251001-v1:0"
  }

  expect_failures = [var.model]
}

run "a_versioned_model_id_is_accepted" {
  command = plan

  variables {
    model = "anthropic.claude-haiku-4-5-20251001-v1:0"
  }
}

run "the_model_is_not_a_wildcard_or_an_arn" {
  command = plan

  variables {
    model = "*"
  }

  expect_failures = [var.model]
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

}

run "every_role_carries_the_boundary" {
  command = apply

  assert {
    condition = (
      aws_iam_role.run.permissions_boundary == var.permissions_boundary_arn
      && aws_iam_role.schedule.permissions_boundary == var.permissions_boundary_arn
    )
    error_message = "The deployment may only create roles under the permissions boundary."
  }
}

run "a_boundary_of_another_name_is_refused" {
  command = plan

  variables {
    permissions_boundary_arn = "arn:aws:iam::123456789012:policy/other"
  }

  expect_failures = [var.permissions_boundary_arn]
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
