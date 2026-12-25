# Hosting on Azure

How to put the server on Azure Container Apps. After the setup, each change merged into `main` is deployed once CI passes. The public server runs this way, at `https://unitedstats-mcp.gentlecliff-3b1e258e.eastus.azurecontainerapps.io`.

## Cost

One copy that is always on, with half a processor and 1 GB of memory, in East US:

| Use | US dollars a month |
|---|---|
| Nobody calls it | 11.66 |
| It works two hours a day | 13.93 |
| It works without pause | 38.88 |

These are [list prices](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Azure%20Container%20Apps%27%20and%20armRegionName%20eq%20%27eastus%27) read in December 2026 for a month of 30 days, before tax: per second, $0.000024 for a processor at work, $0.000003 for an idle one and $0.000003 for each GB of memory. They leave out:

- **The free amount.** Azure gives each subscription [180,000 processor-seconds and 360,000 GB-seconds a month](https://learn.microsoft.com/en-us/azure/container-apps/billing). All apps in a subscription share it, so another app may already use it.
- **Requests past two million a month,** at $0.40 a million.
- **Logs and outgoing traffic,** which Azure bills apart.

With `--min-replicas 0` it costs almost nothing when nobody calls. The first call after a pause then waits for the server to start, and Excel links are lost at each pause. The hourly check in `uptime.yml` would also wake it.

## What to know first

- **BLS allows 25 queries a day without a key, for the whole server.** All its users share them. Each series is kept for up to six hours, which stretches them, but a public server can run out. A free key in `BLS_API_KEY` raises the limit to 500.
- **The server is open to anyone.** Each caller may make 120 requests a minute. To close it, set `UNITEDSTATS_AUTH_TOKEN`.
- **1 GB has not been tested under load.** The server takes about 100 MB at start, and keeps up to 256 MB of downloaded data. If Azure restarts it for lack of memory, double both numbers in `deploy.yml`. That doubles the cost.

## Setup

You need the [Azure command line](https://learn.microsoft.com/cli/azure/install-azure-cli), signed in with `az login`, as someone who may create resources and assign roles.

If your account has several subscriptions, check which one `az account show` names before you start. The commands act on that one, so a wrong default creates the server, and its charges, somewhere else. Add `--subscription` with the right id to each command, or choose it first with `az account set`.

**1. Create the app.** It starts with a sample image from Microsoft, which does not answer on this port. The first deployment replaces it. Charges start here.

```bash
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.OperationalInsights --wait
az group create --name unitedstats-rg --location eastus
az containerapp env create --name unitedstats-env --resource-group unitedstats-rg --location eastus
az containerapp create --name unitedstats-mcp --resource-group unitedstats-rg \
  --environment unitedstats-env --image mcr.microsoft.com/k8se/quickstart:latest \
  --ingress external --target-port 8000 --cpu 0.5 --memory 1Gi \
  --min-replicas 1 --max-replicas 1
```

**2. Let GitHub deploy to it.** This creates an identity that only the `main` branch of this repository can use, and that can change only this app. No password is stored.

```bash
az identity create --name unitedstats-deploy --resource-group unitedstats-rg --location eastus
CLIENT_ID=$(az identity show -g unitedstats-rg -n unitedstats-deploy --query clientId -o tsv)
PRINCIPAL_ID=$(az identity show -g unitedstats-rg -n unitedstats-deploy --query principalId -o tsv)
az identity federated-credential create --name main --identity-name unitedstats-deploy \
  --resource-group unitedstats-rg --issuer https://token.actions.githubusercontent.com \
  --subject "repo:laboratoriolide@124412052/unitedstats-mcp@1504658733:ref:refs/heads/main" \
  --audiences api://AzureADTokenExchange
APP_ID=$(az containerapp show -g unitedstats-rg -n unitedstats-mcp --query id -o tsv)
GROUP_ID=$(az group show -n unitedstats-rg --query id -o tsv)
az role assignment create --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal --role Contributor --scope "$APP_ID"
az role assignment create --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal --role Reader --scope "$GROUP_ID"
```

The subject has to match what GitHub sends, letter by letter. The numbers are the ids of the organization and the repository. For another repository, print it with:

```bash
gh api repos/OWNER/REPO \
  --jq '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id):ref:refs/heads/main"'
```

If the sign-in still fails, the error of the deploy job shows the subject that GitHub sent.

**3. Print the values that GitHub needs.**

```bash
echo "AZURE_CLIENT_ID        $CLIENT_ID"
az account show --query "{AZURE_TENANT_ID:tenantId, AZURE_SUBSCRIPTION_ID:id}" -o yaml
echo "SERVER_URL             https://$(az containerapp show -g unitedstats-rg -n unitedstats-mcp \
  --query properties.configuration.ingress.fqdn -o tsv)"
```

**4. Add them as [repository variables](https://github.com/laboratoriolide/unitedstats-mcp/settings/variables/actions).** They are not secret. `AZURE_CLIENT_ID` turns deployment on, so add it last.

**5. Deploy.** Merge any change, or run CI again on the last commit of `main`. The first time, the image is published as private and Azure cannot read it, so the deploy job fails. Open the package on the [organization's packages page](https://github.com/orgs/laboratoriolide/packages), make it public under "Package settings", and run the failed job again. GitHub does not let you make it private again. If "Public" is greyed out, an owner has to allow it under "Package creation" in the [organization's package settings](https://github.com/organizations/laboratoriolide/settings/packages), and can turn it off again afterwards.

## Undo

`az group delete --name unitedstats-rg` deletes the app and stops the charges. Delete the variable `AZURE_CLIENT_ID` too, so that GitHub stops deploying, and `SERVER_URL`, so that the hourly check stops.
