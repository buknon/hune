# What the bootstrap would create, checked without an AWS account: the provider is mocked, so
# `apply` creates nothing. Run with `terraform test` from the bootstrap folder.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }

  # The provider checks the shape of each ARN it is given, even when it is mocked.
  mock_resource "aws_s3_bucket" {
    defaults = {
      arn    = "arn:aws:s3:::hune-tfstate-test"
      bucket = "hune-tfstate-test"
    }
  }
  mock_resource "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::123456789012:policy/hune-boundary"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/hune-deploy"
    }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:123456789012:log-group:/aws/codebuild/hune-deploy"
    }
  }
  mock_resource "aws_codeconnections_connection" {
    defaults = {
      arn = "arn:aws:codeconnections:us-east-1:123456789012:connection/test"
    }
  }
  mock_resource "aws_codebuild_project" {
    defaults = {
      arn = "arn:aws:codebuild:us-east-1:123456789012:project/hune-deploy"
    }
  }
}

variables {
  contact = "me@example.org"
  email   = "me@example.org"
}

run "the_state_is_private_encrypted_and_kept" {
  command = apply

  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "The state bucket must keep the versions of the state."
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.state.block_public_acls
      && aws_s3_bucket_public_access_block.state.block_public_policy
      && aws_s3_bucket_public_access_block.state.ignore_public_acls
      && aws_s3_bucket_public_access_block.state.restrict_public_buckets
    )
    error_message = "The state bucket must refuse every public access."
  }

  assert {
    condition     = one(one(aws_s3_bucket_server_side_encryption_configuration.state.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    error_message = "The state must be encrypted at rest."
  }

  assert {
    condition = [
      for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement :
      s.Condition.Bool["aws:SecureTransport"] if s.Effect == "Deny" && s.Action == "s3:*"
    ] == ["false"]
    error_message = "The state bucket must refuse every request that is not over TLS."
  }

  assert {
    condition     = one(aws_s3_bucket_ownership_controls.state.rule).object_ownership == "BucketOwnerEnforced"
    error_message = "No ACL may give an object of the state to someone else."
  }
}

run "only_a_push_to_main_starts_the_deployment" {
  command = apply

  assert {
    condition     = length(aws_codebuild_webhook.push.filter_group) == 1
    error_message = "One group of filters only: a second group would be a second way to start a build."
  }

  assert {
    condition = toset([
      for f in one(aws_codebuild_webhook.push.filter_group).filter : "${f.type}=${f.pattern}"
    ]) == toset(["EVENT=PUSH", "HEAD_REF=^refs/heads/main$"])
    error_message = "Only a push to the main branch may start a build: no pull request, no other branch, no tag."
  }

  assert {
    condition = (
      aws_codebuild_project.deploy.source[0].location == "https://github.com/buknon/hune.git"
      && aws_codebuild_project.deploy.source[0].auth[0].type == "CODECONNECTIONS"
      && aws_codebuild_project.deploy.concurrent_build_limit == 1
      && aws_codebuild_project.deploy.service_role == aws_iam_role.deploy.arn
    )
    error_message = "The build must read the GitHub repository through the connection, one build at a time, with its own role."
  }

  assert {
    condition     = aws_cloudwatch_log_group.deploy.retention_in_days == 90
    error_message = "The log of the deployment must be kept 90 days."
  }
}

run "the_deployment_is_given_its_settings_and_no_secret" {
  command = apply

  assert {
    condition = {
      for v in one(aws_codebuild_project.deploy.environment).environment_variable : v.name => v.value
      } == {
      TF_VAR_contact                  = "me@example.org"
      TF_VAR_email                    = "me@example.org"
      TF_VAR_subject                  = "starship"
      TF_VAR_region                   = "us-east-1"
      TF_VAR_permissions_boundary_arn = "arn:aws:iam::123456789012:policy/hune-boundary"
      TF_STATE_BUCKET                 = "hune-tfstate-test"
    }
    error_message = "The deployment must receive the contact, the e-mail, the boundary and the state bucket, and no budget when none is asked."
  }

  assert {
    condition     = alltrue([for v in one(aws_codebuild_project.deploy.environment).environment_variable : v.type == "PLAINTEXT"])
    error_message = "Nothing handed to the deployment is a secret: no store of secrets is needed."
  }
}

run "a_budget_is_handed_over_on_request" {
  command = apply

  variables {
    budget_usd = 5
  }

  assert {
    condition = contains(
      [for v in one(aws_codebuild_project.deploy.environment).environment_variable : "${v.name}=${v.value}"],
      "TF_VAR_budget_usd=5",
    )
    error_message = "The budget must reach the deployment as TF_VAR_budget_usd."
  }
}

run "a_role_can_only_be_created_under_the_boundary" {
  command = apply

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Condition.StringEquals["iam:PermissionsBoundary"] if s.Sid == "CreateRolesUnderTheBoundary"
    ] == [aws_iam_policy.boundary.arn]
    error_message = "iam:CreateRole must require the permissions boundary."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Condition.StringEquals["iam:PermissionsBoundary"] if s.Sid == "ChangeRolePolicies"
    ] == [aws_iam_policy.boundary.arn]
    error_message = "A role without the boundary must not get a policy."
  }

  assert {
    condition = length([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s if s.Effect == "Allow" && length(setintersection(
        toset(flatten([s.Action])),
        toset(["iam:PutRolePermissionsBoundary", "iam:DeleteRolePermissionsBoundary", "iam:AttachRolePolicy", "iam:CreatePolicy", "iam:CreatePolicyVersion"]),
      )) > 0
    ]) == 0
    error_message = "The deployment must not be able to lift a boundary, nor attach a managed policy."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Action if s.Sid == "NeverUntieARoleFromItsBoundary" && s.Effect == "Deny" && s.Resource == "*"
    ] == [["iam:PutRolePermissionsBoundary", "iam:DeleteRolePermissionsBoundary"]]
    error_message = "Lifting a boundary must be denied on every role."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Resource == "arn:aws:iam::123456789012:role/hune-starship-*"
      if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : startswith(a, "iam:")])
    ])
    error_message = "Every right on IAM must be limited to the roles named hune-starship-*."
  }
}

run "the_deployment_cannot_change_its_own_rights" {
  command = apply

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      sort(s.Resource) if s.Sid == "NeverChangeItsOwnRights" && s.Effect == "Deny"
      ] == [sort([
        "arn:aws:iam::123456789012:role/hune-deploy",
        "arn:aws:iam::123456789012:policy/hune-boundary",
        "arn:aws:codebuild:us-east-1:123456789012:project/hune-deploy",
        "arn:aws:codeconnections:us-east-1:123456789012:connection/test",
    ])]
    error_message = "The role, the boundary, the project and the connection must be out of reach of the deployment."
  }

  assert {
    condition = length([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s if s.Effect == "Allow" && length(setintersection(
        toset(flatten([s.Action])), toset(["codebuild:UpdateProject", "codebuild:CreateWebhook", "codebuild:UpdateWebhook", "codebuild:DeleteProject"]),
      )) > 0
    ]) == 0
    error_message = "The deployment must not be able to change the project that runs it."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Resource if s.Sid == "ReadAndWriteTheStateOfTheStack"
    ] == ["arn:aws:s3:::hune-tfstate-test/infra/*"]
    error_message = "The deployment may only touch the state of infra/, not the state of the bootstrap."
  }
}

run "the_deployment_keeps_to_one_region_and_to_hune_names" {
  command = apply

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Sid if s.Effect == "Allow" && s.Resource == "*"
    ] == ["FindAlarms"]
    error_message = "Only the reading of alarms may name no resource, since its API cannot."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      try(s.Condition.StringEquals["aws:RequestedRegion"], "") == "us-east-1"
      if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : anytrue([for p in ["lambda:", "sqs:", "sns:", "scheduler:", "cloudwatch:", "s3:CreateBucket"] : startswith(a, p)])])
    ])
    error_message = "Every regional right of the deployment must be tied to the region."
  }

  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : !contains(flatten([s.Action]), "*")])
    error_message = "No statement may allow every action."
  }
}

run "the_roles_of_the_stack_can_never_delete_or_reach_iam" {
  command = apply

  assert {
    condition = length([
      for action in flatten([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s.Action]) :
      action if strcontains(action, "Delete") || strcontains(action, "*") || startswith(action, "iam:")
    ]) == 0
    error_message = "The boundary must hold no delete, no wildcard action and no right on IAM."
  }
}
