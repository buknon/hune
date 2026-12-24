# What the deployment may do, and what the roles it creates may ever do.
#
# Two layers:
#   - the boundary caps every role that infra/ creates (the function's and the schedule's);
#   - the role of the deployment may create a role only with that boundary, and only for the
#     resources named hune-<subject>-*, in one region.

locals {
  app = "hune-${var.subject}" # every resource of infra/ starts with this
  at  = "${var.region}:${local.account}"
  here = {
    StringEquals = { "aws:RequestedRegion" = var.region }
  }

  boundary_arn = aws_iam_policy.boundary.arn
  role_arn     = "arn:aws:iam::${local.account}:role/${local.name}"
}

# --- The boundary ------------------------------------------------------------------------------
# The most a role of the deployment can ever do, whatever its own policy says. It is the union of
# what infra/main.tf gives the function and the schedule, widened to the names hune-*. Nothing here
# deletes anything, and nothing reaches IAM.

resource "aws_iam_policy" "boundary" {
  name        = "hune-boundary"
  description = "Hune: the most a role created by the deployment can do"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:${local.at}:log-group:/aws/lambda/${local.app}*:*"
      },
      {
        Sid      = "ReadAndWriteFiles"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "arn:aws:s3:::${local.app}-*/*"
      },
      {
        Sid      = "ListFiles"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = "arn:aws:s3:::${local.app}-*"
      },
      {
        Sid      = "SendTheDigest"
        Effect   = "Allow"
        Action   = "sns:Publish"
        Resource = "arn:aws:sns:${local.at}:${local.app}*"
      },
      {
        # The model and its profile are fixed by the role itself. The ARNs here stop at the kind
        # of resource, and the profile is the US one (ADR 0008, second amendment).
        Sid    = "CallAModel"
        Effect = "Allow"
        Action = "bedrock:InvokeModel"
        Resource = [
          "arn:aws:bedrock:${local.at}:inference-profile/us.*",
          "arn:aws:bedrock:*::foundation-model/*",
        ]
      },
      {
        Sid      = "StartTheFunction"
        Effect   = "Allow"
        Action   = "lambda:InvokeFunction"
        Resource = "arn:aws:lambda:${local.at}:function:${local.app}*"
      },
      {
        Sid      = "KeepWhatCouldNotBeDelivered"
        Effect   = "Allow"
        Action   = "sqs:SendMessage"
        Resource = "arn:aws:sqs:${local.at}:${local.app}*"
      },
    ]
  })
}

# --- The role of the deployment -------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "deploy" {
  name              = "/aws/codebuild/${local.name}"
  retention_in_days = 90
}

resource "aws_iam_role" "deploy" {
  name = local.name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "codebuild.amazonaws.com" }
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = local.account
          "aws:SourceArn"     = "arn:aws:codebuild:${local.at}:project/${local.name}" # this project, no other
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "deploy" {
  name = "deploy"
  role = aws_iam_role.deploy.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      # --- The build itself: its log, the repository, the state -----------------------------------
      {
        Sid       = "WriteItsLog"
        Effect    = "Allow"
        Action    = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource  = "${aws_cloudwatch_log_group.deploy.arn}:*"
        Condition = local.here
      },
      {
        Sid    = "ReadTheRepository"
        Effect = "Allow"
        Action = [
          "codeconnections:GetConnection",
          "codeconnections:GetConnectionToken",
          "codeconnections:UseConnection",
        ]
        Resource = aws_codeconnections_connection.github.arn
      },
      {
        Sid       = "ListTheStateOfTheStack"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.state.arn
        Condition = { StringLike = { "s3:prefix" = ["infra/*"] } }
      },
      {
        Sid      = "ReadAndWriteTheStateOfTheStack"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.state.arn}/infra/*"
      },
      {
        # The S3 backend writes terraform.tfstate.tflock while it works and removes it after. The
        # state itself cannot be deleted from here.
        Sid      = "RemoveItsLockFile"
        Effect   = "Allow"
        Action   = "s3:DeleteObject"
        Resource = "${aws_s3_bucket.state.arn}/infra/*.tflock"
      },

      # --- What infra/main.tf creates ---------------------------------------------------------------
      {
        # No DeleteBucket and no DeleteObject: the data outlives the stack (ADR 0008).
        Sid    = "DataBucket"
        Effect = "Allow"
        Action = [
          "s3:CreateBucket", "s3:ListBucket",
          "s3:GetBucketLocation", "s3:GetBucketAcl", "s3:GetBucketCORS", "s3:GetBucketWebsite",
          "s3:GetBucketVersioning", "s3:GetAccelerateConfiguration", "s3:GetBucketRequestPayment",
          "s3:GetBucketLogging", "s3:GetLifecycleConfiguration", "s3:GetReplicationConfiguration",
          "s3:GetEncryptionConfiguration", "s3:GetBucketObjectLockConfiguration", "s3:GetBucketTagging",
          "s3:GetBucketPolicy", "s3:GetBucketPublicAccessBlock",
          "s3:PutBucketVersioning", "s3:PutBucketPublicAccessBlock", "s3:PutBucketPolicy",
          "s3:DeleteBucketPolicy", "s3:PutBucketTagging",
        ]
        Resource  = "arn:aws:s3:::${local.app}-*"
        Condition = local.here
      },
      {
        Sid    = "Topic"
        Effect = "Allow"
        Action = [
          "sns:CreateTopic", "sns:DeleteTopic", "sns:GetTopicAttributes", "sns:SetTopicAttributes",
          "sns:Subscribe", "sns:Unsubscribe", "sns:GetSubscriptionAttributes",
          "sns:SetSubscriptionAttributes", "sns:ListTagsForResource", "sns:TagResource", "sns:UntagResource",
        ]
        Resource  = "arn:aws:sns:${local.at}:${local.app}*"
        Condition = local.here
      },
      {
        Sid    = "Function"
        Effect = "Allow"
        Action = [
          "lambda:CreateFunction", "lambda:DeleteFunction", "lambda:GetFunction",
          "lambda:GetFunctionConfiguration", "lambda:GetFunctionCodeSigningConfig",
          "lambda:GetFunctionRecursionConfig", "lambda:GetRuntimeManagementConfig",
          "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:ListVersionsByFunction",
          "lambda:GetPolicy", "lambda:PutFunctionEventInvokeConfig", "lambda:UpdateFunctionEventInvokeConfig",
          "lambda:GetFunctionEventInvokeConfig", "lambda:DeleteFunctionEventInvokeConfig",
          "lambda:ListTags", "lambda:TagResource", "lambda:UntagResource",
        ]
        Resource  = "arn:aws:lambda:${local.at}:function:${local.app}*"
        Condition = local.here
      },
      {
        Sid    = "Queue"
        Effect = "Allow"
        Action = [
          "sqs:CreateQueue", "sqs:DeleteQueue", "sqs:GetQueueUrl", "sqs:GetQueueAttributes",
          "sqs:SetQueueAttributes", "sqs:ListQueueTags", "sqs:TagQueue", "sqs:UntagQueue",
        ]
        Resource  = "arn:aws:sqs:${local.at}:${local.app}*"
        Condition = local.here
      },
      {
        Sid    = "Schedule"
        Effect = "Allow"
        Action = [
          "scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule",
          "scheduler:GetSchedule",
        ]
        Resource  = "arn:aws:scheduler:${local.at}:schedule/default/${local.app}*"
        Condition = local.here
      },
      {
        Sid    = "LogGroupOfTheFunction"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy",
          "logs:DeleteRetentionPolicy", "logs:ListTagsForResource", "logs:ListTagsLogGroup",
          "logs:TagResource", "logs:UntagResource",
        ]
        Resource  = "arn:aws:logs:${local.at}:log-group:/aws/lambda/${local.app}*"
        Condition = local.here
      },
      {
        # The API takes no name to filter on: the provider lists the groups of the account to find one.
        Sid       = "FindLogGroups"
        Effect    = "Allow"
        Action    = "logs:DescribeLogGroups"
        Resource  = "arn:aws:logs:${local.at}:log-group:*"
        Condition = local.here
      },
      {
        Sid    = "Alarms"
        Effect = "Allow"
        Action = [
          "cloudwatch:PutMetricAlarm", "cloudwatch:DeleteAlarms", "cloudwatch:ListTagsForResource",
          "cloudwatch:TagResource", "cloudwatch:UntagResource",
        ]
        Resource  = "arn:aws:cloudwatch:${local.at}:alarm:${local.app}*"
        Condition = local.here
      },
      {
        # DescribeAlarms cannot be limited to an alarm: the Service Authorization Reference lists
        # no resource type for it. It only reads.
        Sid       = "FindAlarms"
        Effect    = "Allow"
        Action    = "cloudwatch:DescribeAlarms"
        Resource  = "*"
        Condition = local.here
      },
      {
        # Budgets is a global service: it has no region to restrict.
        Sid    = "Budget"
        Effect = "Allow"
        Action = [
          "budgets:ViewBudget", "budgets:ModifyBudget",
          "budgets:ListTagsForResource", "budgets:TagResource", "budgets:UntagResource",
        ]
        Resource = "arn:aws:budgets::${local.account}:budget/${local.app}*"
      },

      # --- IAM: roles of the stack, always under the boundary ---------------------------------------
      # IAM is a global service: it has no region to restrict.
      {
        Sid      = "CreateRolesUnderTheBoundary"
        Effect   = "Allow"
        Action   = "iam:CreateRole"
        Resource = "arn:aws:iam::${local.account}:role/${local.app}-*"
        Condition = {
          StringEquals = { "iam:PermissionsBoundary" = local.boundary_arn }
        }
      },
      {
        # Only roles that carry the boundary. The condition key is documented for the policy actions;
        # for the others it is the author's reading and awaits the IAM simulator (README, step 4).
        Sid    = "ChangeRolesUnderTheBoundary"
        Effect = "Allow"
        Action = [
          "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:DeleteRole",
        ]
        Resource = "arn:aws:iam::${local.account}:role/${local.app}-*"
        Condition = {
          StringEquals = { "iam:PermissionsBoundary" = local.boundary_arn }
        }
      },
      {
        # No boundary condition: iam:PermissionsBoundary is not a request key of TagRole, so a
        # condition on it would always refuse (the first build failed on it). The scope is the same
        # as CreateRole's: the roles hune-<subject>-*. Tags carry no right here: no policy of the
        # account reads them (no aws:PrincipalTag, no aws:ResourceTag).
        Sid      = "TagRolesOfTheStack"
        Effect   = "Allow"
        Action   = ["iam:TagRole", "iam:UntagRole"]
        Resource = "arn:aws:iam::${local.account}:role/${local.app}-*"
      },
      {
        Sid    = "ManageRoles"
        Effect = "Allow"
        Action = [
          "iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies",
          "iam:ListInstanceProfilesForRole", "iam:ListRoleTags",
        ]
        Resource = "arn:aws:iam::${local.account}:role/${local.app}-*"
      },
      {
        Sid      = "HandTheRolesToTheirService"
        Effect   = "Allow"
        Action   = "iam:PassRole"
        Resource = "arn:aws:iam::${local.account}:role/${local.app}-*"
        Condition = {
          StringEquals = { "iam:PassedToService" = ["lambda.amazonaws.com", "scheduler.amazonaws.com"] }
        }
      },

      # --- What this role can never do, whatever is allowed above -----------------------------------
      {
        Sid    = "NeverChangeItsOwnRights"
        Effect = "Deny"
        Action = [
          "iam:*Role*", "iam:*Policy*", "iam:*PermissionsBoundary*",
          "codebuild:*", "codeconnections:Update*", "codeconnections:Delete*",
        ]
        Resource = [
          local.role_arn,
          aws_iam_policy.boundary.arn,
          "arn:aws:codebuild:${local.at}:project/${local.name}", # not the resource: the project needs this policy to exist first
          aws_codeconnections_connection.github.arn,
        ]
      },
      {
        Sid      = "NeverUntieARoleFromItsBoundary"
        Effect   = "Deny"
        Action   = ["iam:PutRolePermissionsBoundary", "iam:DeleteRolePermissionsBoundary"]
        Resource = "*"
      },
      {
        Sid      = "NeverTouchTheStateOfTheBootstrap"
        Effect   = "Deny"
        Action   = "s3:*"
        Resource = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/bootstrap/*"]
        Condition = {
          # Only the listing of the bucket, and the objects of infra/, are allowed above.
          StringNotLike = { "s3:prefix" = ["infra/*"] }
        }
      },
    ]
  })
}
