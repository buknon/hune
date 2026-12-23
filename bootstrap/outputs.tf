output "state_bucket" {
  description = "Where the state of infra/ (and of this folder, once moved) is kept. Give it to -backend-config."
  value       = aws_s3_bucket.state.bucket
}

output "github_connection" {
  description = "Authorise this connection in the console (README.md, step 2) before the first push to main."
  value       = aws_codeconnections_connection.github.arn
}

output "project" {
  description = "The CodeBuild project that deploys infra/."
  value       = aws_codebuild_project.deploy.name
}

output "boundary" {
  description = "The permissions boundary that every role of infra/ must carry."
  value       = aws_iam_policy.boundary.arn
}

output "deploy_policy" {
  description = "The policy of the deployment role, to give to the IAM simulator (README.md, step 4)."
  value       = aws_iam_role_policy.deploy.policy
}
