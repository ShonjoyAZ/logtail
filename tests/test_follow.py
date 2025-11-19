"""Tests for ``logtail.follow``: tailing, rotation detection and shutdown."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from logtail.follow import FollowError, Follower, identity, tail_lines


