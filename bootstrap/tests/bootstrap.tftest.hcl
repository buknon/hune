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

  # Made-up ids: the real ones are typed at the apply.
  github_actor_ids = ["1001", "1002"]

  # Pinned so that the bootstrap/terraform.tfvars of the person who applies, which `terraform test`
  # also loads, cannot change what the runs below see.
  budget_usd = null
  subject    = "starship"
  region     = "us-east-1"
  repository = "buknon/hune"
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
      s.Condition.Bool["aws:SecureTransport"] if s.Sid == "DenyUnencryptedTransport"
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
    ]) == toset(["EVENT=PUSH", "HEAD_REF=^refs/heads/main$", "ACTOR_ACCOUNT_ID=^(1001|1002)$"])
    error_message = "Only a push to the main branch, by a listed person, may start a build: no pull request, no other branch, no tag."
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
      s.Condition.StringEquals["iam:PermissionsBoundary"] if s.Sid == "ChangeRolesUnderTheBoundary"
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

run "the_state_is_read_over_tls_1_2_and_old_versions_expire" {
  command = apply

  assert {
    condition = [
      for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement :
      s.Condition.NumericLessThan["s3:TlsVersion"] if s.Sid == "DenyOldTls"
    ] == ["1.2"]
    error_message = "The state bucket must refuse TLS older than 1.2."
  }

  assert {
    condition = (
      one(aws_s3_bucket_lifecycle_configuration.state.rule).noncurrent_version_expiration[0].noncurrent_days == 90
      && one(aws_s3_bucket_lifecycle_configuration.state.rule).status == "Enabled"
    )
    error_message = "Old versions of the state must be removed after 90 days."
  }
}

run "only_the_roles_of_the_stack_can_be_managed_in_iam" {
  command = apply

  # An action added to the deployment role must be added here too, on purpose: this is a list
  # of what is allowed, not of what is forbidden.
  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Action if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : startswith(a, "iam:")])
      ])) == toset([
      "iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateAssumeRolePolicy",
      "iam:DeleteRole", "iam:TagRole", "iam:UntagRole", "iam:GetRole", "iam:GetRolePolicy",
      "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole",
      "iam:ListRoleTags", "iam:PassRole",
    ])
    error_message = "The deployment may only have the IAM actions that infra/ needs."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      try(s.Condition.StringEquals["iam:PermissionsBoundary"], "") == aws_iam_policy.boundary.arn
      if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : contains(["iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:DeleteRole"], a)])
    ])
    error_message = "Every right that changes a role, but its tags, must require the boundary."
  }

  # iam:PermissionsBoundary is no request key of TagRole: a condition on it refuses every call,
  # including the tags given to CreateRole. The scope is the one of CreateRole, and nothing more.
  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      "${join(",", sort(s.Action))} ${s.Resource} ${can(s.Condition) ? "conditional" : "unconditional"}"
      if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : contains(["iam:TagRole", "iam:UntagRole"], a)])
    ] == ["iam:TagRole,iam:UntagRole arn:aws:iam::123456789012:role/hune-starship-* unconditional"]
    error_message = "TagRole and UntagRole must be allowed in one statement, on hune-starship-* only, with no condition."
  }

  # Not on the role of the deployment, nor on the boundary, nor on any role outside hune-<subject>-*:
  # the pattern does not match them, and the explicit denial covers the role of the deployment.
  assert {
    condition = (
      !startswith("arn:aws:iam::123456789012:role/hune-deploy", trimsuffix("arn:aws:iam::123456789012:role/hune-starship-*", "*"))
      && contains(flatten([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : s.Resource if s.Sid == "NeverChangeItsOwnRights"]), "arn:aws:iam::123456789012:role/hune-deploy")
      && contains(flatten([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : s.Action if s.Sid == "NeverChangeItsOwnRights"]), "iam:*Role*")
    )
    error_message = "The deployment must not be able to tag its own role."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Condition.StringEquals["iam:PassedToService"] if s.Effect == "Allow" && contains(flatten([s.Action]), "iam:PassRole")
    ] == [["lambda.amazonaws.com", "scheduler.amazonaws.com"]]
    error_message = "A role may only be passed to Lambda and to Scheduler."
  }
}

run "the_state_of_the_bootstrap_is_out_of_reach" {
  command = apply

  # The checks below hold for every statement of that name: there must be exactly one.
  assert {
    condition = (
      length([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : 1 if s.Sid == "NeverTouchTheStateOfTheBootstrap"]) == 1
      && length([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : 1 if s.Sid == "ListTheStateOfTheStack"]) == 1
    )
    error_message = "The statements that guard the state of the bootstrap must exist."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Action if s.Sid == "NeverTouchTheStateOfTheBootstrap" && s.Effect == "Deny"
    ] == ["s3:*"]
    error_message = "Every S3 action on the state of the bootstrap must be denied."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      toset(s.Resource) == toset(["arn:aws:s3:::hune-tfstate-test", "arn:aws:s3:::hune-tfstate-test/bootstrap/*"])
      if s.Sid == "NeverTouchTheStateOfTheBootstrap"
    ])
    error_message = "The denial must cover the bucket and the bootstrap/ key."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      toset(s.Condition.StringNotLike["s3:prefix"]) == toset(["infra/*"])
      if s.Sid == "NeverTouchTheStateOfTheBootstrap"
    ])
    error_message = "Only the listing of infra/ may escape the denial."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      toset(s.Condition.StringLike["s3:prefix"]) == toset(["infra/*"])
      if s.Sid == "ListTheStateOfTheStack"
    ])
    error_message = "The deployment may only list the state of infra/."
  }

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Resource if s.Sid == "RemoveItsLockFile"
    ] == ["arn:aws:s3:::hune-tfstate-test/infra/*.tflock"]
    error_message = "The deployment may only delete lock files, never the state."
  }
}

run "only_this_project_can_use_the_role" {
  command = apply

  assert {
    condition = (
      jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Principal.Service == "codebuild.amazonaws.com"
      && jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "123456789012"
      && jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["aws:SourceArn"] == "arn:aws:codebuild:us-east-1:123456789012:project/hune-deploy"
    )
    error_message = "Only the project hune-deploy, of this account, may take the role."
  }
}

run "every_right_on_logs_is_tied_to_the_region" {
  command = apply

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Condition.StringEquals["aws:RequestedRegion"] == "us-east-1"
      if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : startswith(a, "logs:")])
    ])
    error_message = "Every right on logs must be tied to the region."
  }
}

run "the_inputs_are_checked" {
  command = plan

  variables {
    subject = "tfstate"
  }

  expect_failures = [var.subject]
}

run "a_wildcard_subject_is_refused" {
  command = plan

  variables {
    subject = "a*"
  }

  expect_failures = [var.subject]
}

run "a_malformed_actor_id_is_refused" {
  command = plan

  variables {
    github_actor_ids = ["octocat"]
  }

  expect_failures = [var.github_actor_ids]
}

run "at_least_one_actor_is_needed" {
  command = plan

  variables {
    github_actor_ids = []
  }

  expect_failures = [var.github_actor_ids]
}

run "a_region_and_a_repository_are_checked" {
  command = plan

  variables {
    region     = "everywhere*"
    repository = "not a repository"
  }

  expect_failures = [var.region, var.repository]
}
