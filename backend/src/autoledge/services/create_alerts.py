from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime

import datetime
from autoledge.models import FinancialAccount
from autoledge.models.alert import Alert, AlertCategory
from autoledge.models.transaction import Transaction

#TEMP
ACCOUNT_WARNING_THRESH = 200
ACCOUNT_DIFF_THRESH = 2000

@dataclass
class Previous_Account_Details:
    """Store needed information from previous account instance to be compared to the new 
    account instance."""
    currency: str | None
    current_balance: Decimal | None
    inactive_since: datetime | None
    #known_vendors: list[str]

def detect_account_alerts(previous_account_state: Previous_Account_Details, 
                             account: FinancialAccount) -> list[Alert]:
    """Check the account, any of the conditions tripped generates an alert.
    Returns a list of alerts, so tripping multiple conditions generates multiple
    alerts, in the future one alert will be generated with multiple conditions."""
    
    # Store the alerts too be returned in a list
    alerts_list: list[Alert] = []
    change_in_balance = False

    # If new account create new account alert and supply it
    # Return as previous account information is needed for other errors to be possible
    if (previous_account_state is None):
        alerts_list.append(create_alert(account, AlertCategory.NEW_ACC_CREATION))
        return alerts_list

    # Check account balance difference
    acc_balance_diff = account.current_balance - previous_account_state

    # If a significant change in account balance is detected
    if (acc_balance_diff <= -ACCOUNT_DIFF_THRESH):
        alerts_list.append(create_alert(account, AlertCategory.HIGH_PURCHASE))

    # If the balance level falls to low, only if account balance has decreased
    # TODO: have the minimum balance alert set by the user in a settings page
    if (acc_balance_diff < 0 and account.current_balance <= ACCOUNT_WARNING_THRESH):
        alerts_list.append(create_alert(account, AlertCategory.LOW_ACC_BALANCE))

    # If a new vendor is purchased from
    # Step 1: compare list of transactions to current list
    # Step 2: check if vendor ID matches any previous vendors appearing on the list
    # TODO: store list of vendors traded with in each account
    #if (account.known_vendors != previous_account_state.known_vendors):

    # If account activity level has changed
    if ((account.inactive_since is not None and previous_account_state.inactive_since is None) or
        (account.inactive_since is None and previous_account_state.inactive_since is not None)):
        alerts_list.append(create_alert(account, AlertCategory.ACC_ACTIVE_STATUS))

    # If account currency has changed
    if (account.currency != previous_account_state.currency):
        alerts_list.append(create_alert(account, AlertCategory.ACC_CURR_CHANGE))

    return alerts_list


def create_alert(account: FinancialAccount, suppliedAlertCat: AlertCategory) -> Alert:
    """Create alert object supplying category"""
    # Get current time
    time_of_alert = datetime.now(UTC)
    
    title = "";
    message = f"Hello, {account.name} important event detected at {time_of_alert}!"

    # Temporary will need proper message creation in the future
    if (suppliedAlertCat==AlertCategory.LOW_ACC_BALANCE):
        title = f"A new account was created"
    elif (suppliedAlertCat==AlertCategory.NEW_VENDOR):
        title = f"A purchase from a new vendor was detected"
    elif (suppliedAlertCat==AlertCategory.HIGH_PURCHASE):
        title = f"A high purchase was detected"
    elif (suppliedAlertCat==AlertCategory.ACC_ACTIVE_STATUS):
        title = f"Account activity change detected"
    elif (suppliedAlertCat==AlertCategory.NEW_ACC_CREATION):
        title = f"A new account was created"
    elif (suppliedAlertCat==AlertCategory.ACC_CURR_CHANGE):
        title = f"Account currency was changed"

    # Create alert object
    new_alert = Alert(
        business_id=account.business_id,
        account_id=account.id,
        alert_cat=suppliedAlertCat,
        alert_title=title,
        alert_message=message
            )

    # If enabled, send email notification:
    # send_email_notification(new_alert)

    return new_alert

#def send_email_notification(alert: Alert):
#    """Send a email notification to the proper reciepent, in the future a
#    optional setting will determine """

    # Maybe send a email