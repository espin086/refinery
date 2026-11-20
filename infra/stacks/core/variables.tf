variable "stage" {
  type        = string
  default     = "poc"
  description = "Deployment stage; part of every resource name."
}

variable "region" {
  type    = string
  default = "us-west-2"
}

variable "force_destroy" {
  type        = bool
  default     = false
  description = "Empty the zone buckets on destroy (refinery destroy --include-data)."
}
