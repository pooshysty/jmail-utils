from __future__ import annotations

from jmail_utils.normalize.body import normalize_body_with_quote_markers, normalize_body, split_body_views
from jmail_utils.normalize.similarity import containment_offset, short_token_subset



def test_quote_header_stripping_removes_sent_date_and_reply_to_lines() -> None:
    text = """no excuse

----- Original Message -----
From: \"Wexner, Les\" <LesW@Limitedbrands.com>
To: jeeproject@yahoo.com
Sent: Thursday, June 26, 2008 5:45:03 PM
Date: Thu, 26 Jun 2008 17:45:03 -0400
Reply-To: assistant@example.com
Subject: Important

Always be careful.
"""
    normalized = normalize_body(text)
    assert "no excuse" in normalized
    assert "always be careful" in normalized
    assert "sent thursday" not in normalized
    assert "date thu" not in normalized
    assert "reply to assistant" not in normalized
    assert "subject important" not in normalized
    assert "from wexner" not in normalized
    assert "to jeeproject" not in normalized



def test_split_body_views_separates_lead_in_and_quoted_tail() -> None:
    text = """no excuse

----- Original Message -----
From: \"Wexner, Les\" <LesW@Limitedbrands.com>
To: jeeproject@yahoo.com
Sent: Thursday, June 26, 2008 5:45:03 PM
Subject:

Abigail told me the result...all I can say is I feel sorry.
Always be careful.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))
    assert views.lead_in_text == "no excuse"
    assert "abigail told me" in views.quoted_text
    assert "always be careful" in views.quoted_text



def test_split_body_views_handles_markup_wrapped_redacted_on_wrote() -> None:
    text = """thank you for your time

<change><u>On Nov 13, 2018, at 3:42</u></change> PM.
wrote:

Hello Richard,
It was a pleasure speaking with you.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "thank you for your time"
    assert "hello richard" in views.quoted_text
    assert "pleasure speaking" in views.quoted_text


def test_split_body_views_handles_blank_gap_redacted_on_wrote() -> None:
    text = """sorry i missed you today

On Jan 15. 2019. at 4:54 PM.

wrote:

Rich,

Thank you for taking the time to speak to me today.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "sorry i missed you today"
    assert "rich" in views.quoted_text
    assert "thank you for taking the time" in views.quoted_text


def test_split_body_views_handles_mailto_tail_line_continued_on_wrote() -> None:
    text = """9 ok

<u>On Mon, Sep 13, 2010 at</u> 9:51 PM, <mailto
<mailtc > wro e:

Jeffrey,
Redacted person is asking if she can come later tomorrow.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "9 ok"
    assert "jeffrey" in views.quoted_text
    assert "redacted person is asking" in views.quoted_text



def test_split_body_views_handles_soft_break_ocr_wrote_variants() -> None:
    text = """First result seems good.

On Sep 10, 2011,=at 1:13 PM, Jeffrey Epstein < <mailto:jeevacation@gmail.com> wro=e:

good, storm in carib

On Sat, Sep 10, 2011 at 6:42 AM, < <mailto:redacted> wrot=:

I will call you.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "first result seems good."
    assert "good storm in carib" in views.quoted_text
    assert "will call you" in views.quoted_text



def test_footer_truncation_handles_ocr_confidentiality_tail() -> None:
    text = """You need to talk to boss

=C2 please note

The information co=tained in this communication is confidential, may be attorney-client pr=vileged, may constitute inside information, and is intended only for the use of the addressee. The property of JEE.
Unauthorized use= disclosure or copying of this communication or any part thereof is str=ctly prohibited and may be unlawful.
"""
    normalized = normalize_body(text)
    assert normalized == "you need to talk to boss"


def test_quoted_confidentiality_footer_and_mime_tail_are_stripped() -> None:
    text = """How about tomorrow Sunday, 11am your place. No food, just coffee. EB

Sent from my iPhone

> On Sep 21, 2013, at 18:21, Jeffrey Epstein wrote:
>
> anytime tonite or tomorrow. i will re arrange my schedule if you need time
>
> --
> ***********************************************************
> The information contained in this communication is
> confidential, may be attorney-client privileged, may
> constitute inside information, and is intended only for
> the use of the addressee.
>
> --047d7b86f558326f6b04e6e6561c
> Content-Type: text/html; charset=ISO-8859-1
> Content-Transfer-Encoding: quoted-printable
>
> anytime tonite or tomorrow .=A0 i will re arrange my sched=
> ule if you need time
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "how about tomorrow sunday 11am your place. no food just coffee. eb"
    assert views.quoted_text == "anytime tonite or tomorrow. i will re arrange my schedule if you need time"
    assert "confidential" not in views.full_text
    assert "content type" not in views.full_text
    assert "047d7b86f558326f6b04e6e6561c" not in views.full_text


def test_jpmorgan_email_disclaimer_is_stripped_from_quoted_tail() -> None:
    text = """Do u know a catherine keating (sp?_

From: Jeffrey Epstein
To: Jes Staley
Sent: Mon Jun 14 16:20:06 2010
Subject Re:

do you mean t&a

On Mon, Jun 14, 2010 at 3:25 PM, Jes Staley <> wrote:

He has a S&A next to him.

This email is confidential and subject to important disclaimers and conditions including on offers for the purchase or sale of securities, accuracy and completeness of information, viruses, confidentiality, legal privilege, and legal entity disclaimers, available at <u>http://wwwjpmorgan.com/pages/disclosures/email.</u>

*********

The information contained in this communication is confidential, may be attorney-client privileged, may constitute inside information, and is intended only for the use of the addressee. It is the property of Jeffrey Epstein
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "do u know a catherine keating sp"
    assert views.quoted_text == "do you mean t a he has a s a next to him."
    assert "this email is confidential" not in views.full_text
    assert "legal entity disclaimers" not in views.full_text
    assert "jpmorgan" not in views.full_text


def test_jpmorgan_disclaimer_ocr_url_variants_are_stripped() -> None:
    text = """Sempra done. Thanks for the encouragement.

This email is confidential and subject to important disclaimers and conditions including on offers for the purchase or sale of securities, accuracy and completeness ofinformation, viruses, confidentiality, legal privilege, and legal entity disclaimers, available at <u>http://www.jpmorpan.com/pages/disclosures/email.</u>

Confidential Treatment Requested by JPMorgan Chase
"""

    assert normalize_body(text) == "sempra done. thanks for the encouragement."


def test_mime_tail_boundary_requires_content_header() -> None:
    text = """Retain both sides of an ordinary divider.

------------------------------

This is still message content.
"""
    assert "this is still message content" in normalize_body(text)

    mime_text = """Plain text body.

--047d7b86f558326f6b04e6e6561c
Content-Type: text/html; charset=ISO-8859-1
Content-Transfer-Encoding: quoted-printable

<div>Plain text body.</div>
"""
    assert normalize_body(mime_text) == "plain text body."


def test_yahoo_legal_notice_and_promo_tail_are_stripped() -> None:
    text = """lifativity no"e"

----- Original Message ----
From: "DKIESQ@aol.com" <DKIESQ@aol.com>
To: jeeproject@yahoo.com
Sent: Tuesday, January 23, 2007 3:44:39 PM
Subject: Fwd: LIFEATIVIATY CONFERENCE

Please advise.

Darren K. Indyke
Attorney-At-Law
457 Madison Avenue
4th Floor
New York, New York 10022
Tel: 212-750-1176
Fax: 212-750-0381
e-mail: dkiesq@aol.com

Confidentiality Notice: This communication and any attachments contain information from Darren K. Indyke, Esq. that constitute attorney work product or that are otherwise confidential and/or privileged. Except for personal use by the intended recipient, or as expressly authorized by the sender, any person who receives this information is prohibited from disclosing, copying, distributing, and/or using it. If you have received this communication in error, please immediately delete it and all copies, and promptly notify the sender at the above telephone number or electronic mail address. Nothing in this communication is intended to operate as an electronic signature under applicable law.

Note: forwarded message attached.
X-Apparently-To: ceciledejongh@yahoo.com via 206.190.39.68
From: "Judi Nagelberg" <judi@imi.vi>
Subject: LIFEATIVIATY CONFERENCE

Hi Cecile:
I have checked with the Ritz Carlton.

______________________________________________________________________
Sucker-punch spam with award-winning protection.
Try the free Yahoo! Mail Beta.
http://advision.webevents.yahoo.com/mailbeta/features_spam.html
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "lifativity no e"
    assert "please advise" in views.quoted_text
    assert "hi cecile" in views.quoted_text
    assert "confidentiality notice" not in views.full_text
    assert "attorney work product" not in views.full_text
    assert "x apparently to" not in views.full_text
    assert "authentication results" not in views.full_text
    assert "content type" not in views.full_text
    assert "boundary nextpart" not in views.full_text
    assert "sucker punch spam" not in views.full_text
    assert "yahoo mail beta" not in views.full_text


def test_attached_rfc_headers_are_stripped_but_body_is_preserved() -> None:
    text = """yes

----- Original Message ----
From: "DKIESQ@aol.com" <DKIESQ@aol.com>
To: jeeproject@yahoo.com
Sent: Thursday, January 25, 2007 8:34:01 AM
Subject: Fwd: N908JE Invoice

The remaining invoice amount is $22,278.81 after deducting the credit.
Rich and Darren this is the final invoice that Flightstar has for us.
Return-Path: <jetcare@aol.com>
Received: from FWM-D40 (fwm-d40.webmail.aol.com [205.188.162.16]) by ciaaol-r05.mx.aol.com
References: <!~!UENERkVCMDkAAQACAAAAAAAAAAAAAAAAABgAAAAAAAAA9dEE@flightstarjax.com>
To: lvjet@aol.com
Subject: Fwd: N908JE Invoice
Date: Wed, 24 Jan 2007 17:25:51 -0500
In-Reply-To: <!~!UENERkVCMDkAAQACAAAAAAAAAAAAAAAAABgAAAAAAAAA9dEE@flightstarjax.com>
X-MB-Message-Source: WebUI
MIME-Version: 1.0
From: jetcare@aol.com
X-MB-Message-Type: User
Content-Type: multipart/mixed;
    boundary="--------MB_8C90E1DBD807864_120C_C81D_FWM-D40.sysops.aol.com"
boundary="--------MB_8C90E1DBD807864_120C_C81D_FWM-D40.sysops.aol.com"
X-Mailer: AOL WebMail 22250
Message-Id: <8C90E1DBD853D12-120C-695A@FWM-D40.sysops.aol.com>
X-AOL-IP: 205.188.162.16
Hey Lar,
This is the final invoice from Flight Star reflecting the discount we requested.
Thanks
Larry
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "yes"
    assert "remaining invoice amount" in views.quoted_text
    assert "hey lar" in views.quoted_text
    assert "flight star reflecting the discount" in views.quoted_text
    assert "return path" not in views.full_text
    assert "received from" not in views.full_text
    assert "references" not in views.full_text
    assert "x mb message source" not in views.full_text
    assert "message id" not in views.full_text
    assert "boundary mb" not in views.full_text


def test_attachment_header_does_not_become_lead_in_text() -> None:
    text = """Attachments: Mort, Inc Checklist 2018.xlsx; Form 990 2016.pdf
Importance: High

From: Redacted Sender
Sent: Wednesday, August 01, 2018 8:07 AM
To: Redacted Recipient
Subject: 2018 Periodic Review
Importance: High

Hello,

This review relates to the above high-risked accounts.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == ""
    assert "hello" in views.quoted_text
    assert "this review relates" in views.quoted_text
    assert "attachments" not in views.full_text
    assert "mort inc checklist" not in views.full_text
    assert "importance high" not in views.full_text


def test_markdown_attachment_and_inline_image_headers_are_stripped() -> None:
    text = """* **From:** [Redacted]
* **To:** [Redacted]
* **Subject:** FW: Jeffrey Epstein
* **Date:** Tuesday, October 5, 2021, 8:09:54 PM UTC
* **Attachments:** [Redacted] OVS-claim-application.pdf
* **Inline Images:** image001.png

- **From:** [Redacted]
- **Sent:** Tuesday, October 5, 2021, 3:53 PM
- **To:** [Redacted]
- **Cc:** [Redacted]
- **Subject:** FW: Jeffrey Epstein

From:
Sent: Wednesday, April 29, 2020 3:42 PM
To:
Cc:
Subject: Jeffrey Epstein

I have attached the OVS application for [redacted]. Please let me know if you need anything else.
If she is approved, she is going to treat with [redacted].

Thank you so much!

* **Entity:** Edwards Pottinger LLC
* **Title:** Trial Attorney
* **Location:** Fort Lauderdale, Florida 33301, Suite 2
* **Contact Information:** Direct Dial is provided but obscured.

EFTA00077349
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == ""
    assert "ovs application" in views.quoted_text
    assert "thank you so much" in views.quoted_text
    assert "attachments" not in views.full_text
    assert "inline images" not in views.full_text
    assert "image001" not in views.full_text
    assert "edwards pottinger" not in views.full_text
    assert "direct dial" not in views.full_text


def test_attachment_header_continuation_does_not_become_lead_in_text() -> None:
    text = """Attachments: doc04024420190225182200.pdf
Untitled attachment 00272.htm

Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584

Begin forwarded message:

From: Redacted Sender
Date: February 25, 2019 at 6:22:05 PM EST
To: Redacted Recipient

CS 3051ci
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "doc04024420190225182200.pdf" not in views.full_text
    assert "untitled attachment" not in views.full_text
    assert "richard kahn" not in views.full_text
    assert views.lead_in_text == ""
    assert "cs 3051ci" in views.quoted_text


def test_signature_only_wrapper_is_stripped_before_forwarded_message() -> None:
    text = """Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584

Begin forwarded message:

From: Redacted Sender
Date: February 25, 2019 at 6:22:05 PM EST
To: Redacted Recipient

CS 3051ci
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == ""
    assert "richard kahn" not in views.full_text
    assert "cs 3051ci" in views.quoted_text


def test_prose_before_signature_wrapper_is_preserved() -> None:
    text = """Can you please have this information entered?
Thank you.

Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584

Begin forwarded message:

From: Redacted Sender
Date: February 25, 2019 at 6:22:05 PM EST
To: Redacted Recipient

CS 3051ci
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "can you please have this information entered thank you."
    assert "richard kahn" not in views.full_text
    assert "cs 3051ci" in views.quoted_text


def test_signature_only_message_without_forward_marker_is_preserved() -> None:
    text = """Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "richard kahn" in views.lead_in_text
    assert "hbrk associates" in views.lead_in_text
    assert views.quoted_text == ""


def test_attachment_header_continuation_stops_before_body_text() -> None:
    text = """Attachments: 06_Zorro Development Corp_3'Bs U.C_10-16-2015.pdf; D personal_102115.pdf;
Untitled attachment 24516.txt

Please process the attached wires tomorrow.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "zorro development" not in views.full_text
    assert "untitled attachment" not in views.full_text
    assert "please process the attached wires tomorrow" in views.lead_in_text


def test_wrapped_attachment_filename_list_is_stripped() -> None:
    text = """Attachments: image5.JPG; image1.JPG; Untitled attachment 00423.txt; image2.JPG; Untitled
attachment 00426.txt; image3.JPG; Untitled attachment 00429.txt

Completed.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "image5" not in views.full_text
    assert "attachment 00426" not in views.full_text
    assert views.lead_in_text == "completed."


def test_categorized_attachment_header_list_is_stripped() -> None:
    text = """They are attached. I'm including the BOP affidavits as well. Thanks.
Do you mind sending me the briefing and affidavits?
**Attachments:**
* Declarations:
 * Declaration of Redacted - ECF 24.pdf
 * Supplemental Declaration of Redacted - ECF 39.pdf
* Briefs:
 * Times v BOP, Government Opening Brief - ECF 25.pdf
 * Times v BOP, Government Reply Brief - ECF 41.pdf

The last four documents are the briefs. The rest are the affidavits. I will send the transcript when I have it.

Begin forwarded message:

From: Redacted
Subject: RE: Times v BOP Briefs and Affidavits

They are attached. I'm including the BOP affidavits as well. Thanks.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "declaration of redacted" not in views.full_text
    assert "government opening brief" not in views.full_text
    assert "the last four documents are the briefs" in views.lead_in_text
    assert "they are attached" in views.quoted_text


def test_mime_attachment_placeholders_are_stripped() -> None:
    text = """Ok I'll pass this info along. Separately do we have an update on today's interview timing wise?

On Aug 29, 2019, at 10:48, wrote:

The attached are voicemails our office has received regarding Epstein. There are actually a few that I think merit
a call back and might be of investigative value.

Thanks,

Assistant United States Attorney
Southern District of New York

From:
Sent: Thursday, August 29, 2019 10:01 AM
To:
Subject: Epstein calls

I just want to be sure that you received all of these previous calls.

<mime-attachment>

<mime-attachment>

* <mime-attachment>

EFTA00080963
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "update on today s interview" in views.lead_in_text
    assert "voicemails our office has received" in views.quoted_text
    assert "previous calls" in views.quoted_text
    assert "mime attachment" not in views.full_text


def test_generated_email_header_image_summary_scaffold_is_stripped() -> None:
    text = """For anyone who plans to participate, see below. No dial in.

This image is not a chart. It is an email header with the following key information:

* **From:** [Redacted sender name]
* **Sent:** Monday, July 1, 2019, 1:34 PM
* **To:** [Redacted recipients]
* **Cc:** [Redacted recipients]

Subject: Re: Epstein victim interviews

We'll come over for the 2:00 and call from your shop.

On Jun 29, 2019 6:31 PM, wrote:
Sounds great, thanks.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "for anyone who plans to participate see below. no dial in."
    assert "we ll come over for the 2 00" in views.quoted_text
    assert "sounds great thanks" in views.quoted_text
    assert "this image is not a chart" not in views.full_text
    assert "key information" not in views.full_text
    assert "redacted sender name" not in views.full_text


def test_generated_metadata_only_key_information_block_is_stripped() -> None:
    text = """Hi  Thank you for asking. We will be presenting the witness testimony after the indictment.

**Key Information:**

* **Sender:** Assistant U.S. Attorney (USAFLS)
* **Date Sent:** Monday, June 23, 2008, 9:18 AM
* **Recipient:** (USAFLS)
* **CC Recipients:** [Redacted]
* **Subject:** RE: Grand Jury on 6/26 and 7/1

I assume you will be presenting your witness testimony first?
"""
    normalized = normalize_body(text)

    assert "we will be presenting the witness testimony" in normalized
    assert "i assume you will be presenting" in normalized
    assert "key information" not in normalized
    assert "date sent monday june 23 2008" not in normalized
    assert "cc recipients redacted" not in normalized


def test_generated_plain_this_is_email_metadata_block_is_stripped() -> None:
    text = """Brad

This is an email.
Sender: Richard Kahn
Sent: Friday, November 02, 2018 9:16 AM
Recipient: Stewart Oldfield
Cc: Bradley Gillin
Subject: J Epstein Foundation Inc. a/c

Please note that Erika Kellerhals does not have signing authority on this account.
"""
    normalized = normalize_body(text)

    assert "brad" in normalized
    assert "please note that erika kellerhals" in normalized
    assert "this is an email" not in normalized
    assert "sender richard kahn" not in normalized
    assert "subject j epstein foundation" not in normalized


def test_generated_this_image_email_metadata_block_is_stripped() -> None:
    text = """Importance: High

This image is an email.

* **From:** Bradley Gillin
* **Sent:** Friday, November 02, 2018 10:43 PM
* **To:** Vijay-A Sawant
* **Cc:** Stewart Oldfield
* **Subject:** Hyperion Air LLC - KYC
* **Importance:** High

Vijay,

See below.
"""
    normalized = normalize_body(text)

    assert "vijay see below" in normalized
    assert "this image is an email" not in normalized
    assert "bradley gillin" not in normalized
    assert "importance high" not in normalized


def test_generated_email_header_descriptor_lines_are_stripped() -> None:
    text = """FYI

Begin forwarded message:

This image is not a chart. It is an email header.

**Key Information:**

* **Sender:** Bella Klein
* **Subject:** Debit card
* **Date:** December 22, 2017
* **Recipient:** Cynthia Rodriguez
* **Cc Recipients:** Bradley Gillin, Richard Kahn

Cynthia,

We took out cash today using the new debit card.
"""
    normalized = normalize_body(text)

    assert "fyi" in normalized
    assert "cynthia we took out cash today" in normalized
    assert "this image is not a chart" not in normalized
    assert "key information" not in normalized
    assert "bella klein" not in normalized


def test_generated_email_excerpt_descriptor_line_is_stripped() -> None:
    text = """Begin forwarded message:

This image is an email excerpt.

**Key Information:**

* **From:** Zorro Ranch
* **Date:** June 7, 2017 at 6:30:39 PM EDT
* **To:** Una Pascal, Bella Klein, Rich Kahn
* **Subject:** Re: Bank Error

Good Evening Una

Bank charges from $20.00 to $2.00 have been added.
"""
    normalized = normalize_body(text)

    assert "good evening una" in normalized
    assert "bank charges from" in normalized
    assert "this image is an email excerpt" not in normalized
    assert "key information" not in normalized
    assert "zorro ranch" not in normalized


def test_generated_standalone_not_chart_descriptor_line_is_stripped() -> None:
    text = """Begin forwarded message:

This image is not a chart.

Key Information:
* **Sender:** Bella Klein
* **Subject:** Debit card
* **Date:** December 22, 2017, 9:39:45 AM EST
* **To:** Cynthia Rodriguez
* **Cc:** Bradley Gillin, Richard Kahn

Cynthia,

We took out cash today using the new debit card.
"""
    normalized = normalize_body(text)

    assert "cynthia we took out cash today" in normalized
    assert "this image is not a chart" not in normalized
    assert "key information" not in normalized
    assert "bella klein" not in normalized


def test_generated_redacted_header_descriptor_is_stripped() -> None:
    text = """Kind regards,
Aracely Sanchez

This image is not a chart. It appears to be a snippet of an email header.

Key information:
* **Date:** 12/26/2013 12:31 PM
* **Subject:** Re: Fw: Cinq Case Number

The "From," "To," and "Cc:" fields are redacted and contain no visible information.

classification: For internal use only

Hello Aracely,

we cannot act on lotus notes information.
"""
    normalized = normalize_body(text)

    assert "kind regards aracely sanchez" in normalized
    assert "classification for internal use only hello aracely" in normalized
    assert "we cannot act on lotus notes information" in normalized
    assert "this image is not a chart" not in normalized
    assert "from to and cc fields are redacted" not in normalized


def test_generated_this_is_email_not_chart_sentence_is_stripped() -> None:
    text = """Go green. Consider the environment before printing this email.

This is an email, not a chart.
"""
    normalized = normalize_body(text)

    assert normalized == "go green. consider the environment before printing this email."


def test_generated_contact_card_summary_block_is_stripped() -> None:
    text = """Hi, Cynthia, Please see my responses to your questions below and please see the attached docs. Thanks.

This image contains contact information for Darren K. Indyke and his firm, Darren K. Indyke, PLLC.

* **Name:** Darren K. Indyke
* **Firm:** Darren K. Indyke, PLLC
* **Address:** 575 Lexington Avenue, 4th Floor, New York, New York 10022
* **Contact Details:** Telephone, Telecopier, Mobile, and email are listed but redacted with black ink.
"""
    normalized = normalize_body(text)

    assert normalized == "hi cynthia please see my responses to your questions below and please see the attached docs. thanks."


def test_generated_business_signature_summary_block_is_stripped() -> None:
    text = """Please re-open account. The KYC is still valid.

Thanks,
JJ

This image is not a chart. It is a business signature block.

Key Information:
* **Name:** JJ Litchford
* **Title:** Associate Banker
* **Company:** Deutsche Bank Trust Company Americas
* **Division:** Deutsche Asset & Wealth Management
* **Slogan:** Passion to Perform
"""
    normalized = normalize_body(text)

    assert "please re open account" in normalized
    assert "thanks jj" in normalized
    assert "business signature block" not in normalized
    assert "jj litchford" not in normalized
    assert "passion to perform" not in normalized


def test_generated_key_information_signature_card_summary_is_stripped() -> None:
    text = """Call me

**Key Information:**

*   **Name:** Jes Staley
*   **Title:** CEO
*   **Company:** J.P.Morgan Asset Management
*   **Address:** 270 Park Avenue, Floor 47, New York, NY 10017
*   **Contact Information:** Phone and Fax numbers are redacted (blacked out).

Asset Management

www.jpmorgan.com/am

not "partner with" you tell me what direction you have decided.
"""
    normalized = normalize_body(text)

    assert "call me" in normalized
    assert "not partner with you tell me" in normalized
    assert "key information" not in normalized
    assert "jes staley" not in normalized
    assert "phone and fax numbers" not in normalized
    assert "asset management" not in normalized
    assert "jpmorgan.com" not in normalized


def test_mixed_key_information_summary_is_not_partially_stripped() -> None:
    text = """This image contains a series of emails, not a chart.

**Key Information:**

*   **Date:** Wednesday, December 18, 2019
*   **Topics Discussed:** Meeting scheduling and recent meetings.
*   **Participants:** Several individuals.

Hey guys, just checking in.
"""
    normalized = normalize_body(text)

    assert "key information" in normalized
    assert "topics discussed meeting scheduling" in normalized
    assert "hey guys just checking in" in normalized


def test_generated_contact_info_image_summary_is_stripped() -> None:
    text = """Hi - I think you already have this, but, if not:

Can you put me down for a half-hour on Thursday, 6/26, in the morning, for an indictment.

Thank you!

Assistant U.S. Attorney

This image is not a chart. It displays contact information, with labels "Phone" and "Fax" followed by redacted information.
"""
    normalized = normalize_body(text)

    assert "can you put me down" in normalized
    assert "assistant u.s. attorney" in normalized
    assert "this image is not a chart" not in normalized
    assert "labels phone and fax" not in normalized


def test_yahoo_mobile_signature_is_stripped() -> None:
    text = """Dear Jeff,

Hope this email finds you well.

Warmest,

Purevsuren
Ambassador of Mongolia

Sent from Yahoo Mail for iPhone <https://overview.mail.yahoo.com/?src=iOS>
"""

    normalized = normalize_body(text)

    assert "hope this email finds you well" in normalized
    assert "sent from yahoo mail" not in normalized
    assert "overview.mail.yahoo.com" not in normalized



def test_short_token_subset_detects_tiny_wrapper_notes() -> None:
    assert short_token_subset(("fyi",), ("fyi", "eb", "former", "israeli"), max_tokens=5) is True
    assert short_token_subset(("time", "left"), ("scheduling", "note", "callback"), max_tokens=5) is False



def test_containment_offset_finds_small_prefix_inside_longer_text() -> None:
    long_text = "fyi eb former israeli prime minister ehud barak"
    assert containment_offset("fyi", long_text, min_chars=3) == 0
    assert containment_offset("former israeli", long_text, min_chars=6) == 7



def test_signature_tail_truncation_removes_trailing_contact_block() -> None:
    text = """Please move the appointment to next week

Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584
"""
    normalized = normalize_body(text)
    assert normalized == "please move the appointment to next week"


def test_signature_tail_truncation_handles_blank_line_sparse_contact_block() -> None:
    text = """Please advise if it is ok to pay $100,000.


Rich Kahn

New York Strategy Group LLC

457 Madison Avenue, 4th Floor

New York, NY 10021

tel 212-891-6430

fax 212-750-2408

cell 917-414-7584
"""
    normalized = normalize_body(text)
    assert normalized == "please advise if it is ok to pay 100 000."


def test_signature_tail_truncation_handles_redacted_domain_and_apply_link() -> None:
    text = """Thanks Ed.

Jo-Ann Z. Brown | Fifth Third Mortgage
Assistant Vice President, NMLS 414603
Mortgage Loan Officer
2501 Blue Ridge Rd, Suite 100
Raleigh, NC 27607

com

Office
Cell
E-Fax

Click Here to Apply

-----Original Message-----
From: Cabrera, Edward
Sent: Thursday, November 13, 2014 1:02 PM
Subject: RE: Vickers 420361321

I will take a look at let you guys know.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "thanks ed."
    assert "fifth third mortgage" not in views.lead_in_text
    assert "click here to apply" not in views.full_text
    assert "i will take a look" in views.quoted_text


def test_signature_tail_truncation_handles_deutsche_bank_visual_card() -> None:
    text = """Hi - They will pick up the euros tomorrow. Thank you

Best,
Amanda Kirby

[x]

Amanda Kirby

Deutsche Bank Trust Company Americas
WM Americas
345 Park Avenue, 24th Fl
10154-0004 New York, NY, USA
Tel.:
Fax: +1 646 863-9836
Email:

Passion to Perform

From: bellaklein [mailto:
Sent: Wednesday, July 29, 2015 1:11 PM
To: Amanda Kirby
Subject: Re: Euro Request [I]

Hi Amanda,
Please let the branch know that we will pickup Euros tomorrow morning.

On Jul 29, 2015, at 1:03 PM, Amanda Kirby <redacted> wrote:

Hi Bella,
The euros have arrived
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "hi they will pick up the euros tomorrow. thank you best amanda kirby"
    assert "deutsche bank trust company" not in views.lead_in_text
    assert "passion to perform" not in views.full_text
    assert "please let the branch know" in views.quoted_text
    assert "the euros have arrived" in views.quoted_text


def test_deutsche_bank_disclaimer_and_mail_attachment_signature_are_stripped() -> None:
    text = """Good morning Amanda and Paul...
Would Monday Oct. 7th anytime between 3-6pm be good for an appt w/Paul and the DB team?

On Sep 23, 2013, at 5:13 PM, Amanda Kirby wrote:

Classification: Public

Hi Lesley,

I just got off the phone with Harry and he let me know that Jeffrey asked to set up a meeting with Paul and the DB team.

Thank you

Best,
Amanda Kirby

.....................................................................................................................................................................................

<Mail Attachment.gif>

Amanda Kirby
Associate
Deutsche Bank Trust Company Americas
345 Park Avenue, 27th Fl
New York, NY, USA 10154-0004
Tel.
Fax
Email

<Mail Attachment.gif>

---
This communication may contain confidential and/or privileged information. If you are not the intended recipient (or have received this communication in error) please notify the sender immediately and destroy this communication. Any unauthorized copying, disclosure or distribution of the material in this communication is strictly forbidden.

Deutsche Bank does not render legal or tax advice, and the information contained in this communication should not be regarded as such.

---
This communication may contain confidential and/or privileged information.

CONFIDENTIAL - PURSUANT TO FED. R. CRIM. P. 6(e)
DB-SDNY-0029004
SDNY_GM_00175188
EFTA01343983
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text.startswith("good morning amanda and paul")
    assert "jeffrey asked to set up a meeting" in views.quoted_text
    assert "thank you best amanda kirby" in views.quoted_text
    assert "mail attachment.gif" not in views.full_text
    assert ".........." not in views.full_text
    assert "deutsche bank trust company" not in views.full_text
    assert "this communication may contain" not in views.full_text
    assert "deutsche bank does not render" not in views.full_text


def test_deutsche_bank_disclaimer_is_stripped_before_forwarded_by_boundary() -> None:
    text = """---------- Forwarded message ----------
From: Steven Elkman
To: jeevacation@gmail.com
Date: Thu, 2 Apr 2009 15:21:51 -0400
Subject: Fw: funding

Steven Munro Elkman
Client Advisor
Managing Director
Deutsche Bank Alex. Brown
A Division of Deutsche Bank Securities, Inc.
280 Park Avenue, 3 East
New York, NY 10017
phone
fax

This communication may contain confidential and/or privileged information. If you are not the intended recipient (or have received this communication in error) please notify the sender immediately and destroy this communication. Any unauthorized copying, disclosure or distribution of the material in this communication is strictly forbidden.

Deutsche Bank does not render legal or tax advice, and the information contained in this communication should not be regarded as such. Forwarded by Steven Elkman/db/dbcom on 04/02/2009 03:21 PM -----

Confidential Treatment Requested by JPMorgan Chase
JPM-SDNY-00000226
EFTA_00187571
EFTA01300108

"Bruce H. Lipnick"
To: Steven Elkman/db/dbcom@DBAmericas
Subject: funding

Steven,
As per your request please find enclosed a presentation on our capital raise.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "this communication may contain" not in views.full_text
    assert "strictly forbidden" not in views.full_text
    assert "deutsche bank does not render" not in views.full_text
    assert "forwarded by steven elkman" not in views.full_text
    assert "steven munro elkman" in views.full_text
    assert "2009 03 21 pm" not in views.full_text
    assert "as per your request" in views.quoted_text


def test_deutsche_bank_disclosures_footer_is_stripped_after_original_message() -> None:
    text = """After he will be added to the account, can we obtain a debit card for him.

Thank you,
Bella

> On Jun 15, 2018, at 12:57 PM, redacted wrote:
> Classification: Confidential
> Bella,
> Confirmed. For a signatory, we require:
> - Copy of ID
> - Address
> - TIN/Gov ID #
> - Employers Name and Address
> Regards,
> Vice President
> Deutsche Bank Wealth Management
> 345 Park Avenue, 24th Fl
> Securities offered through Deutsche Bank Securities Inc.
>
> -----Original Message---
> From: Bella Klein
> Sent: Friday, June 15, 2018 12:22 PM
> Hi
> Would like to follow up on the signatory with a Brazilian passport Thank you, Bella.
>
> this communication. Any unauthorized copying, disclosure or distribution of the material in this
> communication is strictly forbidden.
>
> This communication may contain confidential and/or privileged information. If you are not the intended
> recipient (or have received this communication in error) please notify the sender immediately and destroy
> Please refer to https://db.com/disclosures for additional EU corporate and regulatory disclosures.
>
CONFIDENTIAL - PURSUANT TO FED. R. CRIM. P. 6(e)
DB-SDNY-0031661
SDNY_GM_00177845
EFTA01345365
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "after he will be added" in views.lead_in_text
    assert "confirmed. for a signatory" in views.quoted_text
    assert "brazilian passport" in views.quoted_text
    assert "this communication may contain" not in views.full_text
    assert "strictly forbidden" not in views.full_text
    assert "db.com" not in views.full_text


def test_deutsche_bank_truncated_disclaimer_is_stripped_before_source_stamp() -> None:
    text = """FYI

Richard Kahn
HBRK Associates Inc
575 Lexington Avenue 4th Floor
New York NY 10022
tel
fax
cell

Begin forwarded message:

From: Bella Klein
Subject: Debit card
Date: December 22, 2017 at 9:39:45 AM EST

Cynthia,

We took out cash today using the new debit card. Our card was restricted to $1000 only.

Thank you,
Bella

This communication may contain confidential and/or privileged information. If you are not the intended
recipient (or have received this communication in error) please notify the sender immediately and destroy

CONFIDENTIAL - PURSUANT TO FED. R. CRIM. P. 6(e)
DB-SDNY-0032382
SDNY_GM_00178566
EFTA01345713
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "fyi"
    assert "we took out cash today" in views.quoted_text
    assert "this communication may contain" not in views.full_text
    assert "notify the sender immediately" not in views.full_text
    assert "destroy" not in views.full_text


def test_deutsche_bank_truncated_notify_footer_is_stripped_before_source_stamp() -> None:
    text = """Cynthia,
We made multiple attempts to withdraw any amount in the range of $1001 and $2997. Did not work.

Begin forwarded message:

From: Bella Klein
Subject: DB cash
Date: January 5, 2018 at 12:14:50 PM EST

Cynthia confirmed that we can withdraw 3k cash.

Thank you,
Bella

This communication may contain confidential and/or privileged information. If you are not the intended recipient
(or have received this communication in error) please notify

CONFIDENTIAL - PURSUANT TO FED. R. CRIM. P. 6(e)
DB-SDNY-0032491
SDNY_GM_00178675
EFTA01345799
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "multiple attempts to withdraw" in views.lead_in_text
    assert "confirmed that we can withdraw 3k cash" in views.quoted_text
    assert "this communication may contain" not in views.full_text
    assert "please notify" not in views.full_text


def test_deutsche_bank_alex_brown_email_footer_is_stripped() -> None:
    text = """Good Morning Lisa-

Please see pg. 2 of the attached.
Thank you,
Vahe

-Forwarded by Vahe on 10/09/2013 09:19 AM

From: Jeannette Sutherland
Subject: GM... [I]

classification: For internal use only

Jeannette Sutherland
Deutsche Bank Securities Inc.
345 Park Avenue - 14th FL
New York, NY 10154

This email may contain confidential and/or privileged information. If you are not the intended recipient (or have
received this email in error), please notify the sender immediately and delete the e-mail from your computer.
Any unauthorized copying, disclosure or distribution of the material in this email is prohibited.

Deutsche Bank Alex. Brown does not accept orders and/or instructions regarding your account by email. Any orders
or transactional request sent by e-mail will not be processed until Deutsche Bank Alex. Brown can confirm your
instruction or obtain appropriate written documentation, where necessary.

Deutsche Bank Alex. Brown does not render legal or tax advice, and information contained in this e-mail should
not be regarded as such.
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert "please see pg. 2" in views.lead_in_text
    assert "classification for internal use only" in views.quoted_text
    assert "this email may contain" not in views.full_text
    assert "delete the e mail" not in views.full_text
    assert "does not accept orders" not in views.full_text
    assert "does not render legal or tax advice" not in views.full_text


def test_embedded_image_moved_signature_card_is_stripped_before_quote() -> None:
    text = """Classification: For internal use only

Hi Amanda,
This was just approved! Have a great long weekend.

Kind regards,
Jacqueline Lightbody

(Embedded image moved to file: pic28806.gif)

Jacqueline Lightbody
Vice President | AML Compliance Officer
Deutsche Bank Trust Company Americas
PWM AML Compliance
23rd Floor
60 Wall Street, 10005-2836 New York, NY, USA

(Embedded image moved to file: pic17773.gif)

From: Amanda Kirby
To: Jacqueline Lightbody
Date: 11/07/2013 04:52 PM
Subject: Re: NES, LLC. KYC #: 01141322 [I]

Great. AOG is all set to open the account and just waiting on the KYC approval.

Best,
Amanda Kirby

(Embedded image moved to file: pic01716.gif)

Amanda Kirby
Associate
Deutsche Bank Trust Company Americas
345 Park Avenue, 27th Fl
New York, NY, USA, 10154-0004
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == (
        "classification for internal use only hi amanda this was just approved have a great long weekend. "
        "kind regards jacqueline lightbody"
    )
    assert "great. aog is all set" in views.quoted_text
    assert "best amanda kirby" in views.quoted_text
    assert "embedded image moved" not in views.full_text
    assert "deutsche bank trust company" not in views.full_text


def test_lotus_notes_forwarded_by_marker_splits_before_embedded_image_signature() -> None:
    text = """Classification: For internal use only

For Haze check the spreadsheet below. We are only bringing over the securities on the "DB" tab.

Jeepers we are doing a full transfer. Kevin has account # and Tin

Best,
Amanda Kirby

(Embedded image moved to file: pic06323.gif)

Amanda Kirby
Associate
Deutsche Bank Trust Company Americas

(Embedded image moved to file: pic31320.gif)

----- Forwarded by Amanda Kirby/db/dbcom on 09/18/2013 04:20 PM -----

From: Harry Beller
To: Amanda Kirby
Date: 09/18/2013 10:52 AM
Subject: Securities

Amanda

Attached are the positions to ACAT and those that are staying by JPM.
Harry
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == (
        "classification for internal use only for haze check the spreadsheet below. "
        "we are only bringing over the securities on the db tab. jeepers we are doing a full transfer. "
        "kevin has account and tin best amanda kirby"
    )
    assert "attached are the positions to acat" in views.quoted_text
    assert "forwarded by amanda" not in views.full_text
    assert "embedded image moved" not in views.full_text
    assert "deutsche bank trust company" not in views.full_text


def test_signature_tail_truncation_preserves_sparse_one_word_reply() -> None:
    text = """Mongolia??

Nathan

Example Strategy Group LLC

123 Main Street

New York, NY 10021

tel 212-555-0100

fax 212-555-0101
"""
    normalized = normalize_body(text)
    assert normalized.startswith("mongolia")


def test_signature_tail_truncation_preserves_short_scheduling_footer_context() -> None:
    text = """Mongolia??

Sent from my iPhone

Please direct all scheduling inquiries to my office at: lhsoffice@lawrencesummers.com

Follow me on twitter @lhsummers

www.larrysummers.com
"""
    normalized = normalize_body(text)
    assert "mongolia" in normalized
    assert "scheduling inquiries" in normalized


def test_signature_tail_truncation_preserves_footer_only_message() -> None:
    text = """Sent from my iPhone

Please direct all scheduling inquiries to my office at: lhsoffice@lawrencesummers.com

Follow me on twitter:

www.larrysummers.com
"""
    normalized = normalize_body(text)
    assert "please direct all scheduling inquiries" in normalized



def test_signature_tail_truncation_preserves_forwarded_content_after_signature() -> None:
    text = """See below

Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584

----- Original Message -----
From: Carluz Toylo <zulrac@icloud.com>
Subject: Stanley Steemer

See attached photo all ongoing works are still active.
"""
    marked = normalize_body_with_quote_markers(text)
    views = split_body_views(marked)

    assert views.lead_in_text == "see below"
    assert "see attached photo all ongoing works are still active." in views.quoted_text
    assert "hbrk associates" not in marked
    assert "tel 212" not in marked


def test_signature_tail_truncation_handles_name_org_address_without_phone_before_quote() -> None:
    text = """Any answer?

Paul Barrett

Alpha Group Capital LLC 142 W 57th Street, 11th Floor, New York, NY 10019

ALPHA GROUP
CAPITAL

From: Paul Barrett
Sent: Tuesday, October 3, 2017 10:37 PM
To: Rafael
Subject: Apple gift card

Rafael

Now that we moved the positions into the account when do we get the Apple gift card?

Thanks

Paul

Paul Barrett

Alpha Group Capital LLC
142 W 57th Street, 11th Floor, New York, NY 10019
ALPHA GROUP
CAPITAL
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "any answer"
    assert views.quoted_text.startswith("rafael now that we moved")
    assert "alpha group capital" not in views.lead_in_text
    assert "alpha group capital" not in views.quoted_text


def test_signature_tail_truncation_handles_source_footer_then_image_signature() -> None:
    text = """Please call me.

From: Rafael.Otoya@tdameritrade.com [mailto:Rafael.Otoya@tdameritrade.com]
Sent: Monday, September 25, 2017 12:57 PM
To: Richard
Cc: Paul Barrett
Subject: Transfer of Assets Form

Hello, Richard & Paul. Here is the Transfer of Assets form, per my conversation with Paul.

Also, the resolution will be sent via our Communication Center in our website www.tdameritrade.com.

Kind regards,

Rafael

CONFIDENTIAL

SDNY_GM_00012324
EFTA_00122973
EFTA01268397

A man in a suit and tie.

Rafael Otoya

Senior Financial Consultant

TD

Ameritrade

4600 Alliance Gateway Freeway
Fort Worth, TX 76577
Direct: 817-490-2081 Fax: 402-970-8391
Email: rafael.otoya@tdameritrade.com
Service and Trading: 800-669-3900
Option 1 - Quotes
Option 2 - Automated phone system for trading/quotes
Option 3 - To speak with a representative
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == "please call me."
    assert "kind regards rafael" in views.quoted_text
    assert "a man in a suit" not in views.quoted_text
    assert "td ameritrade" not in views.quoted_text
    assert "senior financial consultant" not in views.quoted_text


def test_signature_tail_truncation_handles_visual_card_signature_without_caption_before_quote() -> None:
    text = """Hello, Richard. Got your email. I will send it to my Client Service Specialist for processing.

Rafael Otoya
Senior Financial Consultant

TD

Ameritrade

4600 Alliance Gateway Freeway
Fort Worth, TX 76577
Direct: 817-490-2081Fax: 402-970-8391
Email: rafael.otoya@tdameritrade.com
Service and Trading: 800-669-3900
Option 1 - Quotes
Option 2 - Automated phone system for trading/quotes
Option 3 - To speak with a representative

From: Richard Kahn
Sent: Thursday, September 28, 2017 9:44 AM
To: Otoya, Rafael C
Subject: TD - Stock Transfer Form

please advise when stocks will appear in our account thank you

Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 212-971-1306
fax 212-320-0381
cell 917-414-7584
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == (
        "hello richard. got your email. i will send it to my client service specialist for processing."
    )
    assert views.quoted_text == "please advise when stocks will appear in our account thank you"
    assert "rafael otoya" not in views.lead_in_text
    assert "td ameritrade" not in views.lead_in_text


def test_signature_tail_truncation_keeps_message_signoff_before_visual_card_signature() -> None:
    text = """Classification: For internal use only
Deleted the Insurance Trust and returned to your queue. Thanks.

Regards,
Brad

Bradley Gillin
Vice President
Deutsche Bank Wealth Management
345 Park Avenue, 24th Fl
New York, NY 10154
Securities offered through Deutsche Bank Securities Inc.

From: Yoonsun Chung
Sent: Friday, November 16, 2018 4:44 PM
To: Bradley Gillin
Subject: RE: Epstein Insurance Trust [I] [C]

Classification: Confidential
SO then we cannot kill the case. I will reject it back to you and please resubmit with the clients
that will need the regular review done.

Yoonsun Chung
Vice President | AML Compliance
Deutsche Bank
60 Wall Street, 10005-2836 New York, NY, USA
"""
    views = split_body_views(normalize_body_with_quote_markers(text))

    assert views.lead_in_text == (
        "classification for internal use only deleted the insurance trust and returned to your queue. "
        "thanks. regards brad"
    )
    assert "bradley gillin" not in views.lead_in_text
    assert "deutsche bank wealth management" not in views.lead_in_text
    assert "so then we cannot kill the case" in views.quoted_text


def test_signature_tail_truncation_does_not_treat_narrative_person_phrase_as_image_caption() -> None:
    text = """The account never had a negative balance.

Finally, Experton reached the person in charge of the account today and that person said the reason was account activity.

Experton wants to know if she should push hard.

Sincerely,

Darren K. Indyke
Attorney-At-Law
457 Madison Avenue
Fourth Floor
New York, New York 10022
Telephone: 212-750-1176
Telecopier: 212-750-0381
Mobile: 862-485-6315
e-mail: dkiesq@aol.com
"""
    normalized = normalize_body(text)

    assert "the account never had a negative balance" in normalized
    assert "person in charge of the account" in normalized
    assert "darren k indyke" not in normalized
