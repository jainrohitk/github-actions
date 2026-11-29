#!/usr/bin/env bash
set -Eeuo pipefail

: "${DEPLOY_ENVIRONMENT:?Missing deployment environment}"
: "${IMAGE_REPOSITORY:?Missing image repository}"
: "${IMAGE_DIGEST:?Missing image digest}"
: "${RELEASE_STRATEGY:=rolling}"
: "${MONITORING_ENABLED:=false}"
: "${INGRESS_HOST:=}"
: "${TRACING_ENDPOINT:=}"
: "${PROMETHEUS_URL:=}"

[[ "$DEPLOY_ENVIRONMENT" =~ ^(dev|qa|uat|staging|production)$ ]]
[[ "$IMAGE_DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]]
[[ "$IMAGE_REPOSITORY" =~ ^ghcr.io/[a-z0-9._/-]+$ ]]
[[ "$RELEASE_STRATEGY" =~ ^(rolling|blue-green|canary)$ ]]
[[ "$MONITORING_ENABLED" == true || "$MONITORING_ENABLED" == false ]]
if [[ "$RELEASE_STRATEGY" == canary ]]; then
  [[ "$MONITORING_ENABLED" == true && -n "$PROMETHEUS_URL" && -n "$INGRESS_HOST" ]] || {
    echo "::error::Canary requires ingress, Prometheus, ServiceMonitor and real traffic"
    exit 1
  }
fi
permission_status=0
permission=$(kubectl auth can-i patch networkpolicies --namespace "$DEPLOY_ENVIRONMENT" 2>&1) || permission_status=$?
if [[ "$permission" == yes && "$permission_status" == 0 ]]; then
  echo "::error::Delivery credentials must not have NetworkPolicy write permission"
  exit 1
elif [[ "$permission" != no || "$permission_status" != 1 ]]; then
  echo "::error::Unable to verify delivery NetworkPolicy permissions: $permission"
  exit 1
fi

release=fixed-income
namespace="$DEPLOY_ENVIRONMENT"
chart=deploy/helm/fixed-income
baseline=0
active=blue
exists=$(helm list --namespace "$namespace" --all --filter "^$release$" --output json | jq 'length')
if (( exists > 0 )); then
  status=$(helm status "$release" --namespace "$namespace" --output json)
  [[ "$(jq -r '.info.status' <<< "$status")" == deployed ]] || {
    echo "::error::Resolve the existing failed/pending release before promotion"
    exit 1
  }
  baseline=$(jq -r '.version' <<< "$status")
  active=$(helm get values "$release" --namespace "$namespace" --all --output json | jq -r '.activeSlot')
  [[ "$active" == blue || "$active" == green ]]
fi
if (( baseline == 0 )) && [[ "$RELEASE_STRATEGY" != rolling ]]; then
  echo "No deployed baseline; using rolling bootstrap instead of $RELEASE_STRATEGY"
  RELEASE_STRATEGY=rolling
fi

rollback() {
  local result="$1"
  trap - ERR INT TERM
  echo "::error::Deployment failed; restoring baseline revision $baseline"
  if (( baseline > 0 )); then
    helm rollback "$release" "$baseline" --namespace "$namespace" --wait --timeout 5m
  else
    local installed
    installed=$(helm list --namespace "$namespace" --all --filter "^$release$" --output json | jq 'length')
    if (( installed > 0 )); then
      helm uninstall "$release" --namespace "$namespace" --wait --timeout 5m
    fi
  fi
  exit "$result"
}
trap 'rollback $?' ERR
trap 'rollback 130' INT TERM

flags=(
  --namespace "$namespace" --atomic --wait --timeout 5m --history-max 10
  -f "deploy/environments/$namespace.yaml"
  --set-string "image.repository=$IMAGE_REPOSITORY"
  --set "monitoring.enabled=$MONITORING_ENABLED"
  --set-string "tracing.endpoint=$TRACING_ENDPOINT"
)
if (( baseline > 0 )); then flags+=(--reuse-values); fi
if [[ -n "$INGRESS_HOST" ]]; then
  flags+=(--set ingress.enabled=true --set-string "ingress.host=$INGRESS_HOST")
else
  flags+=(--set ingress.enabled=false)
fi

upgrade() {
  helm upgrade --install "$release" "$chart" "${flags[@]}" "$@"
}
smoke() {
  helm test "$release" --namespace "$namespace" --logs --timeout 2m
}

if (( baseline == 0 )) || [[ "$RELEASE_STRATEGY" == rolling ]]; then
  upgrade --set "slots.$active.enabled=true" --set-string "slots.$active.digest=$IMAGE_DIGEST" \
    --set-string "activeSlot=$active" --set canary.enabled=false --set-string testSlot=
  smoke
else
  candidate=green
  if [[ "$active" == green ]]; then candidate=blue; fi
  upgrade --set "slots.$candidate.enabled=true" --set-string "slots.$candidate.digest=$IMAGE_DIGEST" \
    --set canary.enabled=false --set-string "testSlot=$candidate"
  smoke
  if [[ "$RELEASE_STRATEGY" == canary ]]; then
    upgrade --set canary.enabled=true
    sleep 300
    python3 scripts/canary_guard.py "$PROMETHEUS_URL" "$namespace" "$candidate"
  fi
  upgrade --set-string "activeSlot=$candidate" --set canary.enabled=false --set-string testSlot=
  smoke
fi

if [[ -n "$INGRESS_HOST" ]]; then
  curl --fail --silent --show-error --max-time 20 \
    -H 'Content-Type: application/json' \
    --data '{"face_value":1000,"coupon_rate":5,"yield_rate":5,"years":10}' \
    "https://$INGRESS_HOST/api/v1/bonds/price" | \
    python3 -c 'import json,sys; result=json.load(sys.stdin); assert result["price"]=="1000.00" and result["currency"]=="USD"'
fi
echo "Promoted $IMAGE_REPOSITORY@$IMAGE_DIGEST to $namespace using $RELEASE_STRATEGY"
