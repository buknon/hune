# Copy to backend.tf once the state bucket exists, then move the state (README.md, step 4):
#
#   terraform init -migrate-state -backend-config="bucket=<the state_bucket output>"
#
# The bucket name is not written here: it carries a random suffix. Set `region` to the region of
# this folder (var.region): it cannot be a variable in a backend block.
terraform {
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}
